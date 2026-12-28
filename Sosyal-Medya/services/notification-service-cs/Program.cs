using System.Security.Claims;
using System.Text;
using System.Text.Json;
using Microsoft.AspNetCore.Authentication.JwtBearer;
using Microsoft.IdentityModel.Tokens;
using Microsoft.OpenApi.Models;
using MongoDB.Bson;
using MongoDB.Bson.Serialization.Attributes;
using MongoDB.Driver;
using RabbitMQ.Client;
using RabbitMQ.Client.Events;

var builder = WebApplication.CreateBuilder(args);

// --- AYARLAR ---
var mongoUrl = Environment.GetEnvironmentVariable("MONGO_URL") ?? "mongodb://localhost:27017";
var mongoDbName = Environment.GetEnvironmentVariable("MONGO_DB") ?? "notification_db";
var jwtSecret = Environment.GetEnvironmentVariable("JWT_SECRET")
    ?? "gizli-gelistirme-anahtari-en-az-32-karakter-2026";

// --- MONGODB BAĞLANTISI ---
var mongoClient = new MongoClient(mongoUrl);
var database = mongoClient.GetDatabase(mongoDbName);
var notificationsCollection = database.GetCollection<NotificationDoc>("notifications");

builder.Services.AddSingleton(notificationsCollection);
builder.Services.AddHostedService<RabbitMqConsumerService>();

// --- JWT DOĞRULAMA (Python user-service ile birebir uyumlu) ---
builder.Services
    .AddAuthentication(JwtBearerDefaults.AuthenticationScheme)
    .AddJwtBearer(options =>
    {
        options.MapInboundClaims = false; // "sub" claim adını olduğu gibi koru
        options.TokenValidationParameters = new TokenValidationParameters
        {
            ValidateIssuer = false,
            ValidateAudience = false,
            ValidateLifetime = true,
            ValidateIssuerSigningKey = true,
            IssuerSigningKey = new SymmetricSecurityKey(Encoding.UTF8.GetBytes(jwtSecret))
        };
    });

builder.Services.AddAuthorization();

builder.Services.AddCors(options =>
{
    options.AddDefaultPolicy(policy =>
        policy.AllowAnyOrigin().AllowAnyMethod().AllowAnyHeader());
});

// --- SWAGGER (Authorize butonu dahil) ---
builder.Services.AddEndpointsApiExplorer();
builder.Services.AddSwaggerGen(c =>
{
    c.SwaggerDoc("v1", new OpenApiInfo { Title = "Notification Service (C# .NET 8)", Version = "v1" });
    c.AddSecurityDefinition("Bearer", new OpenApiSecurityScheme
    {
        Name = "Authorization",
        Type = SecuritySchemeType.Http,
        Scheme = "bearer",
        BearerFormat = "JWT",
        In = ParameterLocation.Header
    });
    c.AddSecurityRequirement(new OpenApiSecurityRequirement
    {
        {
            new OpenApiSecurityScheme
            {
                Reference = new OpenApiReference { Type = ReferenceType.SecurityScheme, Id = "Bearer" }
            },
            Array.Empty<string>()
        }
    });
});

var app = builder.Build();

app.UseCors();
app.UseSwagger();
app.UseSwaggerUI();
app.UseAuthentication();
app.UseAuthorization();

static int GetCurrentUserId(ClaimsPrincipal user)
{
    var sub = user.FindFirst("sub")?.Value ?? user.FindFirst(ClaimTypes.NameIdentifier)?.Value;
    return int.TryParse(sub, out var id) ? id : throw new UnauthorizedAccessException("Geçersiz token");
}

// --- ENDPOINTLER ---
app.MapGet("/health", () => Results.Ok(new
{
    status = "ok",
    service = "notification-service",
    runtime = "csharp-dotnet8"
}));

app.MapGet("/notifications", async (
    ClaimsPrincipal user,
    IMongoCollection<NotificationDoc> collection,
    bool unread_only = false,
    int limit = 50) =>
{
    var userId = GetCurrentUserId(user);
    var safeLimit = Math.Clamp(limit, 1, 100);

    var filterBuilder = Builders<NotificationDoc>.Filter;
    var filter = filterBuilder.Eq(n => n.UserId, userId);
    if (unread_only)
    {
        filter &= filterBuilder.Eq(n => n.IsRead, false);
    }

    var docs = await collection
        .Find(filter)
        .SortByDescending(n => n.CreatedAt)
        .Limit(safeLimit)
        .ToListAsync();

    var unreadCount = await collection.CountDocumentsAsync(
        filterBuilder.Eq(n => n.UserId, userId) & filterBuilder.Eq(n => n.IsRead, false));

    var items = docs.Select(d => new
    {
        id = d.Id,
        user_id = d.UserId,
        event_type = d.EventType,
        actor_id = d.ActorId,
        actor_username = d.ActorUsername,
        message = d.Message,
        reference_id = d.ReferenceId,
        is_read = d.IsRead,
        created_at = d.CreatedAt.ToString("O")
    });

    return Results.Ok(new
    {
        user_id = userId,
        unread_count = unreadCount,
        count = docs.Count,
        notifications = items
    });
}).RequireAuthorization();

app.MapPatch("/notifications/read-all", async (
    ClaimsPrincipal user,
    IMongoCollection<NotificationDoc> collection) =>
{
    var userId = GetCurrentUserId(user);
    var filter = Builders<NotificationDoc>.Filter.Eq(n => n.UserId, userId)
                 & Builders<NotificationDoc>.Filter.Eq(n => n.IsRead, false);
    var update = Builders<NotificationDoc>.Update.Set(n => n.IsRead, true);

    var result = await collection.UpdateManyAsync(filter, update);
    return Results.Ok(new
    {
        message = "Tüm bildirimler okundu işaretlendi",
        modified_count = result.ModifiedCount
    });
}).RequireAuthorization();

app.MapPatch("/notifications/{notificationId}/read", async (
    string notificationId,
    ClaimsPrincipal user,
    IMongoCollection<NotificationDoc> collection) =>
{
    if (!ObjectId.TryParse(notificationId, out _))
    {
        return Results.BadRequest(new { detail = "Geçersiz bildirim ID formatı" });
    }

    var userId = GetCurrentUserId(user);
    var filter = Builders<NotificationDoc>.Filter.Eq(n => n.Id, notificationId)
                 & Builders<NotificationDoc>.Filter.Eq(n => n.UserId, userId);
    var update = Builders<NotificationDoc>.Update.Set(n => n.IsRead, true);

    var result = await collection.UpdateOneAsync(filter, update);
    if (result.MatchedCount == 0)
    {
        return Results.NotFound(new { detail = "Bildirim bulunamadı" });
    }

    return Results.Ok(new
    {
        message = "Bildirim okundu işaretlendi",
        notification_id = notificationId
    });
}).RequireAuthorization();

app.Run();

// --- VERİ MODELİ (Python MongoDB şemasıyla birebir aynı alan adları) ---
public class NotificationDoc
{
    [BsonId]
    [BsonRepresentation(BsonType.ObjectId)]
    public string Id { get; set; } = string.Empty;

    [BsonElement("user_id")]
    public int UserId { get; set; }

    [BsonElement("event_type")]
    public string EventType { get; set; } = string.Empty;

    [BsonElement("actor_id")]
    public int ActorId { get; set; }

    [BsonElement("actor_username")]
    public string ActorUsername { get; set; } = string.Empty;

    [BsonElement("message")]
    public string Message { get; set; } = string.Empty;

    [BsonElement("reference_id")]
    public string ReferenceId { get; set; } = string.Empty;

    [BsonElement("is_read")]
    public bool IsRead { get; set; }

    [BsonElement("created_at")]
    public DateTime CreatedAt { get; set; } = DateTime.UtcNow;
}

// --- RABBITMQ ARKA PLAN TÜKETİCİSİ ---
public class RabbitMqConsumerService : BackgroundService
{
    private const string ExchangeName = "social_events";
    private const string QueueName = "notification_events_queue";
    private readonly IMongoCollection<NotificationDoc> _collection;
    private readonly string _rabbitHost;

    public RabbitMqConsumerService(IMongoCollection<NotificationDoc> collection)
    {
        _collection = collection;
        _rabbitHost = Environment.GetEnvironmentVariable("RABBITMQ_HOST") ?? "rabbitmq";
    }

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        var routingKeys = new[] { "user.followed", "post.liked", "post.commented" };

        while (!stoppingToken.IsCancellationRequested)
        {
            try
            {
                var factory = new ConnectionFactory { HostName = _rabbitHost };
                using var connection = factory.CreateConnection();
                using var channel = connection.CreateModel();

                channel.ExchangeDeclare(ExchangeName, ExchangeType.Topic, durable: true);
                channel.QueueDeclare(QueueName, durable: true, exclusive: false, autoDelete: false);
                foreach (var key in routingKeys)
                {
                    channel.QueueBind(QueueName, ExchangeName, key);
                }
                channel.BasicQos(0, 10, false);

                var consumer = new EventingBasicConsumer(channel);
                consumer.Received += (_, ea) =>
                {
                    try
                    {
                        var json = Encoding.UTF8.GetString(ea.Body.ToArray());
                        var doc = ParseNotification(json);
                        if (doc is not null)
                        {
                            _collection.InsertOne(doc);
                            Console.WriteLine($"[C# Bildirim] user={doc.UserId} -> {doc.Message}");
                        }
                        channel.BasicAck(ea.DeliveryTag, multiple: false);
                    }
                    catch (Exception ex)
                    {
                        Console.WriteLine($"Bildirim işleme hatası: {ex.Message}");
                        channel.BasicNack(ea.DeliveryTag, multiple: false, requeue: false);
                    }
                };

                channel.BasicConsume(QueueName, autoAck: false, consumer: consumer);
                Console.WriteLine("Notification Service (C# .NET 8) RabbitMQ dinlemeye başladı...");

                while (!stoppingToken.IsCancellationRequested && connection.IsOpen && channel.IsOpen)
                {
                    await Task.Delay(1000, stoppingToken);
                }
            }
            catch (OperationCanceledException)
            {
                break;
            }
            catch (Exception ex)
            {
                Console.WriteLine($"RabbitMQ bağlantı hatası, 3 sn sonra tekrar denenecek: {ex.Message}");
                await Task.Delay(3000, stoppingToken);
            }
        }
    }

    private static NotificationDoc? ParseNotification(string json)
    {
        using var parsed = JsonDocument.Parse(json);
        var root = parsed.RootElement;
        if (!root.TryGetProperty("event", out var eventProp)) return null;

        var eventType = eventProp.GetString();
        var now = DateTime.UtcNow;

        if (eventType == "UserFollowed")
        {
            var actor = root.GetProperty("follower_username").GetString() ?? "Bir kullanıcı";
            var followerId = root.GetProperty("follower_id").GetInt32();
            return new NotificationDoc
            {
                UserId = root.GetProperty("following_id").GetInt32(),
                EventType = eventType,
                ActorId = followerId,
                ActorUsername = actor,
                Message = $"@{actor} seni takip etmeye başladı.",
                ReferenceId = followerId.ToString(),
                IsRead = false,
                CreatedAt = now
            };
        }

        if (eventType == "PostLiked")
        {
            var actor = root.GetProperty("liked_by_username").GetString() ?? "Bir kullanıcı";
            return new NotificationDoc
            {
                UserId = root.GetProperty("author_id").GetInt32(),
                EventType = eventType,
                ActorId = root.GetProperty("liked_by_id").GetInt32(),
                ActorUsername = actor,
                Message = $"@{actor} gönderini beğendi.",
                ReferenceId = root.GetProperty("post_id").GetString() ?? "",
                IsRead = false,
                CreatedAt = now
            };
        }

        if (eventType == "PostCommented")
        {
            var actor = root.GetProperty("commenter_username").GetString() ?? "Bir kullanıcı";
            var text = root.GetProperty("text").GetString() ?? "";
            var preview = text.Length > 60 ? text[..60] : text;
            return new NotificationDoc
            {
                UserId = root.GetProperty("author_id").GetInt32(),
                EventType = eventType,
                ActorId = root.GetProperty("commenter_id").GetInt32(),
                ActorUsername = actor,
                Message = $"@{actor} gönderine yorum yaptı: \"{preview}\"",
                ReferenceId = root.GetProperty("post_id").GetString() ?? "",
                IsRead = false,
                CreatedAt = now
            };
        }

        return null;
    }
}