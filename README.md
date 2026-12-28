# MiniSosyal — Mikroservis Mimarisine Dayalı Sosyal Medya ve Haber Akışı Sistemi

Bu proje, **İleri Yazılım Mimarisi** dersi kapsamında ölçeklenebilirlik, performans ve dayanıklılık gereksinimlerini karşılayan, gevşek bağlı (*loosely coupled*) ve olay güdümlü (*event-driven*) bir mikroservis mimarisi tasarlamak ve gerçekleştirmek amacıyla geliştirilmiştir.

Sistem, beş bağımsız mikroservis, tek giriş noktalı bir API Gateway, mesaj kuyruğu tabanlı asenkron olay akışı, bellek içi önbellekleme (*Fan-out-on-Write*) ve dilden bağımsız (*Polyglot*) servis değişimi özelliklerini barındırır.

---

## 1. Sistem Mimarisi

```mermaid
flowchart TB
    Client["Web Arayüzü (HTML/JS) / REST İstemcileri"]
    GW["API Gateway (Nginx)<br/>Dinamik DNS + X-Request-ID"]

    subgraph Services["Bağımsız Mikroservisler (Docker Network)"]
        US["User / Auth Service<br/>(Python / FastAPI)"]
        SG["Social Graph Service<br/>(Python / FastAPI)"]
        PS["Post Service<br/>(Python / FastAPI)"]
        TS["Timeline / Feed Service<br/>(Python / FastAPI)<br/>Circuit Breaker + Retry"]
        NS["Notification Service<br/>(Python FastAPI veya C# .NET 8)"]
    end

    subgraph Data["Veritabanları & Altyapı (Database per Service)"]
        PG1[("PostgreSQL<br/>user_db")]
        PG2[("PostgreSQL<br/>social_db")]
        MG1[("MongoDB<br/>post_db")]
        MG2[("MongoDB<br/>notification_db")]
        RD[("Redis 7<br/>Timeline & Snapshot Cache")]
        RMQ{{"RabbitMQ 3<br/>Topic Exchange: social_events"}}
    end

    Client --> GW
    GW -->|/api/users/| US
    GW -->|/api/social/| SG
    GW -->|/api/posts/| PS
    GW -->|/api/feed/| TS
    GW -->|/api/notifications/| NS

    US --> PG1
    SG --> PG2
    PS --> MG1
    TS --> RD
    NS --> MG2

    SG -. "user.followed / user.unfollowed" .-> RMQ
    PS -. "post.created / post.deleted<br/>post.liked / post.commented" .-> RMQ
    RMQ -. "post.* & user.*" .-> TS
    RMQ -. "user.followed, post.liked, post.commented" .-> NS

    TS -- "REST (Circuit Breaker + Retry)" --> SG
    TS -- "REST Batch Hydration (Circuit Breaker + Retry)" --> PS
```

---

## 2. Asenkron Olay Akışı (Fan-out-on-Write ve Bildirimler)

```mermaid
sequenceDiagram
    actor Yazar
    participant GW as API Gateway (Nginx)
    participant PS as Post Service
    participant RMQ as RabbitMQ (social_events)
    participant TS as Timeline Service
    participant SG as Social Graph Service
    participant RD as Redis Cache
    actor Takipci

    Yazar->>GW: POST /api/posts/posts (JWT)
    GW->>PS: POST /posts (X-Request-ID)
    PS->>PS: MongoDB (post_db) kayıt
    PS--)RMQ: Publish post.created
    PS-->>Yazar: 201 Created (Anında Yanıt)

    RMQ--)TS: Consume post.created
    TS->>RD: SETEX post_snapshot:{post_id}
    TS->>SG: GET /followers/{author_id}
    SG-->>TS: [takipci_id_1, takipci_id_2, ...]
    TS->>RD: Pipeline LPUSH + LTRIM timeline:{uid}

    Takipci->>GW: GET /api/feed/home (JWT)
    GW->>TS: GET /home
    TS->>RD: LRANGE timeline:{takipci_id}
    TS->>PS: POST /posts/batch (Hydration)
    alt Post Service Erişilebilir
        PS-->>TS: Güncel gönderi detayları
        TS-->>Takipci: 200 OK (source: redis_cache)
    else Post Service Kapalı / Devre OPEN
        TS->>RD: MGET post_snapshot:{ids}
        TS-->>Takipci: 200 OK (degraded: true, source: redis_fallback_cache)
    end
```

---

## 3. Mikroservisler ve Teknoloji Yığını

| Servis | Sorumluluk (Bounded Context) | Çalışma Zamanı | Veri Deposu | İletişim Biçimi |
| :--- | :--- | :--- | :--- | :--- |
| **User / Auth Service** | Kayıt, giriş, JWT üretimi, profil sorgulama | Python 3.11 / FastAPI | PostgreSQL (`user_db`) | Senkron REST |
| **Social Graph Service** | Takip et / takipten çık, takipçi listeleri ve istatistik | Python 3.11 / FastAPI | PostgreSQL (`social_db`) | REST + RabbitMQ Producer |
| **Post (Tweet) Service** | Gönderi oluşturma/silme, beğeni, yorum, toplu okuma (`/batch`) | Python 3.11 / FastAPI | MongoDB (`post_db`) | REST + RabbitMQ Producer |
| **Timeline / Feed Service** | Fan-out-on-Write dağıtımı, Redis akış okuma, Circuit Breaker + Fallback | Python 3.11 / FastAPI | Redis 7 | REST + RabbitMQ Consumer |
| **Notification Service** | Takip, beğeni ve yorum bildirimlerini kalıcı saklama ve okundu işaretleme | Python FastAPI **veya** C# .NET 8 | MongoDB (`notification_db`) | REST + RabbitMQ Consumer |
| **API Gateway** | Tek giriş noktası, dinamik DNS yönlendirme, `X-Request-ID`, statik önyüz | Nginx Alpine | — | Reverse Proxy |

---

## 4. Uygulanan Mimari Desenler ve Kalite Nitelikleri

* **Database per Service & Polyglot Persistence:** Her servis yalnızca kendi veritabanına erişir. İlişkisel veriler için PostgreSQL, doküman yapısındaki gönderi ve bildirimler için MongoDB, yüksek hızlı akış okumaları için Redis tercih edilmiştir.
* **Polyglot Microservices (Dilden Bağımsızlık):** `notification-service`, aynı HTTP sözleşmesi, JWT doğrulaması, RabbitMQ kuyruk yapısı ve MongoDB şemasıyla hem **Python (FastAPI)** hem de **C# (.NET 8 Minimal API)** olarak geliştirilmiştir.
* **Event-Driven Architecture & Fan-out-on-Write:** Yazma ve okuma yolları RabbitMQ (`topic` exchange) ile ayrıştırılmıştır. Yeni gönderi paylaşıldığında takipçi akışlarına dağıtım arka planda asenkron yapılır; ana akış okumaları Redis üzerinden düşük gecikmeyle karşılanır.
* **Resilience (Dayanıklılık):** `timeline-service` içindeki servisler arası HTTP çağrıları zaman aşımı (`timeout=2.5s`), yeniden deneme (`tenacity`), devre kesici (`pybreaker`, 3 ardışık hatada `OPEN`) ve **Redis Snapshot Fallback** (*graceful degradation*) ile korunur.
* **Horizontal Scalability (Yatay Ölçeklenebilirlik):** Sabit dış port bağımlılıkları kaldırılmış ve Nginx üzerinde Docker dahili DNS çözücüsü (`resolver 127.0.0.11`) yapılandırılmıştır. Servisler tek komutla çoklu kopyaya ölçeklenebilir.
* **Distributed Tracing (Temel İstek İzleme):** Nginx her isteğe benzersiz `X-Request-ID` başlığı atar; servisler bu kimliği yanıt başlıklarına ve RabbitMQ mesajlarının `correlation_id` alanına taşır.

---

## 5. Proje Klasör Yapısı

```text
sosyal-medya-microservices/
├── .env                              # Merkezi ortam değişkenleri ve Polyglot seçim anahtarı
├── docker-compose.yml                # Tüm altyapı ve 5 mikroservis tanımı
├── README.md
├── frontend/
│   └── index.html                    # Tüm servisleri kapsayan sade web arayüzü
├── gateway/
│   └── nginx.conf                    # API Gateway ve dinamik DNS yönlendirmesi
├── services/
│   ├── user-service/                 # Modüler FastAPI servisi (app/{config,database,auth,schemas,service,main}.py)
│   ├── social-graph-service/         # Modüler FastAPI servisi (+ messaging.py)
│   ├── post-service/                 # Modüler FastAPI servisi (+ messaging.py)
│   ├── timeline-service/             # Modüler FastAPI servisi (+ resilience.py, messaging.py)
│   ├── notification-service-py/      # Bildirim servisi — Python (FastAPI) sürümü
│   └── notification-service-cs/      # Bildirim servisi — C# (.NET 8) sürümü
└── tests/
    ├── requirements.txt
    ├── test_e2e.py                   # Uçtan uca işlevsel + performans testleri
    └── test_resilience_and_scaling.py # Circuit Breaker, Fallback ve yatay ölçekleme testleri
```

---

## 6. Kurulum ve Çalıştırma

### Ön Koşullar
* Docker Desktop (WSL 2 aktif) ve Docker Compose v2
* Otomatik testler için Python 3.9+

### Sistemi Ayağa Kaldırma
```bash
docker compose up -d --build
```

Tüm servislerin sağlıklı (`healthy` / `Up`) olduğunu doğrulamak için:
```bash
docker compose ps
```

### Erişim Adresleri
* **Web Arayüzü:** `http://localhost:8080`
* **RabbitMQ Yönetim Paneli:** `http://localhost:15672` (`guest` / `guest`)
* **Swagger / OpenAPI Dokümantasyonları (Gateway üzerinden):**
  * User Service: `http://localhost:8080/api/users/docs`
  * Social Graph Service: `http://localhost:8080/api/social/docs`
  * Post Service: `http://localhost:8080/api/posts/docs`
  * Timeline Service: `http://localhost:8080/api/feed/docs`
  * Notification Service: `http://localhost:8080/api/notifications/docs` *(C# sürümünde `/api/notifications/swagger`)*

---

## 7. Polyglot Geçiş, Ölçekleme ve Dayanıklılık Demoları

### A. Bildirim Servisini Python'dan C# (.NET 8) Sürümüne Geçirme
`.env` dosyasındaki `NOTIFICATION_BUILD_DIR` değerini değiştirin:
```env
NOTIFICATION_BUILD_DIR=./services/notification-service-cs
```
Ardından yalnızca bildirim servisini yeniden oluşturun:
```bash
docker compose up -d --build notification-service
```
`GET http://localhost:8080/api/notifications/health` yanıtındaki `runtime` alanının `csharp-dotnet8` olarak değiştiği ve önceki bildirimlerin kesintisiz okunduğu gözlemlenir.

### B. Yatay Ölçekleme (Horizontal Scaling)
```bash
docker compose up -d --scale post-service=3
```
`GET http://localhost:8080/api/posts/health` tekrarlı çağrıldığında `instance_id` değerinin 3 farklı konteyner arasında dağıldığı görülür.

### C. Dayanıklılık (Circuit Breaker + Fallback) Testi
```bash
docker compose stop post-service
```
`GET http://localhost:8080/api/feed/home` 3 kez çağrıldığında `post_service` devre kesicisi `open` durumuna geçer ve sistem hata vermek yerine Redis yedek kopyalarıyla `degraded: true` yanıtı döner. Servisi tekrar başlatmak için:
```bash
docker compose start post-service
```

---

## 8. Otomatik Testlerin Çalıştırılması

```bash
pip install -r tests/requirements.txt

# İşlevsel E2E ve Redis performans testleri
pytest tests/test_e2e.py -v --html=tests/e2e_report.html --self-contained-html

# Circuit Breaker + Fallback ve yatay ölçekleme testleri
pytest tests/test_resilience_and_scaling.py -v --html=tests/resilience_scaling_report.html --self-contained-html
```
