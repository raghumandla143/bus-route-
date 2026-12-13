# MAGIC BUS

A complete Flask and AWS-oriented city bus tracking demonstration. It includes secure sessions, responsive Bootstrap UI, Leaflet/OpenStreetMap live tracking, simulated GPS updates, Haversine nearest-stop calculations, DynamoDB storage, and SNS email alerts.

## 1. Project Abstract

The system helps passengers view city routes, track buses on an interactive map, estimate arrival times, retain travel history, and subscribe to stop-proximity notifications. A local in-memory provider makes every page usable without AWS. AWS mode adds DynamoDB persistence and SNS publishing.

## 2. Problem and Objectives

### Problem Statement

Passengers often cannot verify bus location or arrival time. Manual route boards and disconnected operator updates create uncertainty and missed buses.

### Objectives

- Provide secure passenger registration and login.
- Visualize routes and live bus locations.
- Calculate nearest stops and estimated arrival times.
- Preserve travel and subscription information.
- Support AWS-hosted email alerts and scalable storage.

### Existing and Proposed System

The existing approach commonly relies on static schedules or manual announcements. The proposed system uses a web dashboard and REST GPS endpoint, a continuously refreshed map, cloud storage, and opt-in notifications.

## 3. Architecture

```mermaid
flowchart LR
  Passenger[Passenger Browser] --> Flask[Flask Web Application]
  Flask --> Auth[Authentication / Sessions]
  Flask --> Tracking[Tracking Service]
  Tracking --> Haversine[Haversine and ETA]
  Tracking --> Dynamo[(Amazon DynamoDB)]
  Flask --> SNS[Amazon SNS]
  SNS --> Email[Confirmed Email Subscribers]
  GPS[Simulated GPS / Hardware] -->|POST /api/v1/track| Flask
```

### AWS Architecture

```mermaid
flowchart TB
  User[Browser] --> SG[EC2 Security Group]
  SG --> EC2[EC2 Gunicorn / Flask]
  EC2 -->|IAM Instance Role| DDB[Amazon DynamoDB]
  EC2 -->|IAM Instance Role| SNS[Amazon SNS Topic]
  SNS --> Recipient[Confirmed Email]
  EC2 --> Logs[Amazon CloudWatch Logs]
```

### Database ER Diagram

```mermaid
erDiagram
  USERS ||--o{ TRAVEL_HISTORY : creates
  USERS ||--o{ SUBSCRIPTIONS : manages
  BUS_ROUTES ||--o{ BUS_TRACKING : reports
  BUS_ROUTES ||--o{ TRAVEL_HISTORY : used_by
  USERS {
    string UserID PK
    string Email
    string PasswordHash
  }
  BUS_ROUTES {
    string BusID PK
    string RouteID
    string Source
    string Destination
  }
  BUS_TRACKING {
    string BusID PK
    string TimeStamp SK
  }
  SUBSCRIPTIONS {
    string SubscriptionID PK
  }
  TRAVEL_HISTORY {
    string HistoryID PK
  }
```

### Data Flow

```mermaid
flowchart LR
  A[Registration / Login] --> B[Flask Validation]
  B --> C[(Users in DynamoDB)]
  D[GPS JSON] --> E[Coordinate Validation]
  E --> F[Nearest Stop / ETA]
  F --> G[(BusTracking DynamoDB)]
  F --> H{Within threshold?}
  H -->|Yes| I[SNS Publish]
```

## 4. Project Structure

```text
city-bus-tracking/
├── app.py
├── config.py
├── requirements.txt
├── README.md
├── .env.example
├── services/
├── routes/
├── templates/
├── static/
└── tests/
```

## 5. Local Installation - Windows PowerShell

```powershell
cd "D:\route project"
py -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python app.py
```

Open `http://127.0.0.1:5000`.

Default local mode requires no AWS credentials. Demo buses and routes are generated in memory. Registered data remains until the process restarts.

## 6. Linux / EC2 Installation

```bash
sudo apt update
sudo apt install -y python3 python3-venv git
git clone <repository-url> city-bus-tracking
cd city-bus-tracking
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
nano .env
gunicorn --workers 3 --bind 0.0.0.0:5000 app:app
```

For a persistent process, use systemd or another supervisor and place Gunicorn behind Nginx with HTTPS.

## 7. Configuration

| Variable | Purpose | Default |
|---|---|---|
| `SECRET_KEY` | Flask signed-session secret | development only |
| `ENABLE_AWS` | Enable Boto3 DynamoDB/SNS | false |
| `AWS_REGION` | AWS region | ap-south-1 |
| `SNS_TOPIC_ARN` | SNS notification topic | empty |
| `DYNAMODB_ENDPOINT_URL` | Optional DynamoDB Local URL | empty |
| `SESSION_COOKIE_SECURE` | HTTPS-only session cookies | false |
| `AVG_BUS_SPEED_KMH` | Arrival ETA speed | 25 |
| `PROXIMITY_ALERT_METERS` | SNS proximity threshold | 500 |
| `GOOGLE_MAPS_SERVER_KEY` | Server-side Google Places, Geocoding and Directions key | empty |
| `GOOGLE_MAPS_BROWSER_KEY` | Restricted browser-facing Google Maps JavaScript key | empty |
| `APSRTC_AUTHORIZED_FEED_URL` | Authorized APSRTC or operator JSON feed URL | empty |

In production set `ENABLE_AWS=true`, a random `SECRET_KEY`, `SESSION_COOKIE_SECURE=true`, and the topic ARN.

## 8. DynamoDB Setup

Create tables in the configured region. Example AWS CLI commands:

```bash
aws dynamodb create-table --table-name Users \
  --attribute-definitions AttributeName=UserID,AttributeType=S \
  --key-schema AttributeName=UserID,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST --region ap-south-1

aws dynamodb create-table --table-name BusRoutes \
  --attribute-definitions AttributeName=BusID,AttributeType=S \
  --key-schema AttributeName=BusID,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST --region ap-south-1

aws dynamodb create-table --table-name BusTracking \
  --attribute-definitions AttributeName=BusID,AttributeType=S AttributeName=TimeStamp,AttributeType=S \
  --key-schema AttributeName=BusID,KeyType=HASH AttributeName=TimeStamp,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST --region ap-south-1

aws dynamodb create-table --table-name Subscriptions \
  --attribute-definitions AttributeName=SubscriptionID,AttributeType=S \
  --key-schema AttributeName=SubscriptionID,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST --region ap-south-1

aws dynamodb create-table --table-name TravelHistory \
  --attribute-definitions AttributeName=HistoryID,AttributeType=S \
  --key-schema AttributeName=HistoryID,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST --region ap-south-1
```

Use `EmailIndex` on Users and `UserIDIndex` on Subscriptions for efficient application queries in a production implementation. The current local fallback keeps indexed memory maps.

## 9. SNS and IAM

```bash
aws sns create-topic --name city-bus-alerts --region ap-south-1
aws sns subscribe --topic-arn <TOPIC_ARN> --protocol email --notification-endpoint passenger@example.com
```

Confirm the email through the link received from AWS. SNS email subscriptions are not active until confirmed.

Create an EC2 instance role with two customer-managed policies: restricted DynamoDB actions for the five named tables and `sns:Publish` for only the topic ARN. Attach it to EC2. Do not store access keys in `.env`, source code, or AMI images.

Example DynamoDB policy actions: `dynamodb:PutItem`, `GetItem`, `Query`, `Scan`, `DeleteItem`, `UpdateItem`. Example SNS action: `sns:Publish`.

## 10. EC2 Deployment

1. Create an AWS account and choose `ap-south-1` or another supported region.
2. Create DynamoDB tables and an SNS topic.
3. Create the least-privilege IAM role and attach it to EC2.
4. Launch Amazon Linux 2023 or Ubuntu 22.04.
5. Allow inbound TCP 80/443 and, only if used during setup, SSH 22 from your trusted IP.
6. Install Python, Git, and Nginx.
7. Clone the repository and install requirements.
8. Set environment variables in `/etc/citybus.env` with restrictive permissions.
9. Run Gunicorn as a dedicated unprivileged systemd service.
10. Configure Nginx as a reverse proxy and add HTTPS with a domain and certificate.
11. Monitor Gunicorn and application logs in CloudWatch.

Never expose the Flask development server to production or open SSH to `0.0.0.0/0`.

## 11. REST API

### POST `/api/v1/track`

```json
{
  "bus_id": "BUS101",
  "latitude": 14.4673,
  "longitude": 78.8242,
  "accuracy": 10,
  "speed": 30,
  "heading": 90,
  "timestamp": "2026-12-12T10:30:00Z"
}
```

This endpoint requires an authenticated Flask driver session. The driver's `AssignedBusID` must match `bus_id`. Returns nearest stop, distance, ETA, and accepted GPS metadata. Valid latitude is -90 to 90 and longitude is -180 to 180. Invalid or unknown data returns `400` or `404`; passengers or unassigned users receive `403`.

### GET `/api/v1/buses`

Returns route and latest GPS information for every demo bus.

## 12. Simulated GPS

The application starts with a few known demo coordinates. This is not live hardware data. Replace the seed and track endpoint integration with a secure provider, queue, or vehicle telematics service for real deployment.

### Demonstration Driver Account

Log in with:

- Email: `driver@citybus.local`
- Password: `Driver123!`

Demonstration admin account:

- Email: `admin@citybus.local`
- Password: `Admin123!`

These accounts are clearly seeded demo accounts. Remove or replace them before production deployment.

The account is authorized only for `BUS101`. Open `/driver`, permit browser location access, and select **Start GPS**. HTTPS or `localhost` is required by browser geolocation.

### Passenger Live Tracking

Open `/tracking` after passenger login. The map loads OpenStreetMap road tiles, route polylines, real stop coordinates, and the latest bus position. It polls `/api/v1/buses` every seven seconds and smoothly updates markers.

Example PowerShell request:

```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:5000/api/v1/track" `
  -ContentType "application/json" `
  -Body '{"bus_id":"BUS101","latitude":14.4760,"longitude":78.8300,"accuracy":12,"speed":30,"heading":90,"timestamp":"2026-12-12T10:30:00Z"}'
```

## 13. Functional Test Cases

| ID | Test | Expected result |
|---|---|---|
| FT-01 | Register valid passenger | Account created; password hashed |
| FT-02 | Repeat same email | Duplicate registration rejected |
| FT-03 | Short password | Registration rejected |
| FT-04 | Valid login | Session created and dashboard shown |
| FT-05 | Invalid login | Authentication rejected |
| FT-06 | Access dashboard anonymously | Redirect to login |
| FT-07 | Logout | Session cleared |
| FT-08 | GET routes | Routes and ordered stops displayed |
| FT-09 | POST valid GPS | Tracking record and nearest stop returned |
| FT-10 | Latitude 91 | HTTP 400 validation error |
| FT-11 | Unknown bus ID | HTTP 404 |
| FT-12 | SNS enabled | SNS publish attempted only for valid configured topic |
| FT-13 | Subscribe/unsubscribe | Preference stored/removed |

Run tests:

```powershell
python -m pytest -q
```

## 14. Security Notes

- Passwords use Werkzeug PBKDF2-style secure hashes.
- Private pages use a login-required decorator.
- Session cookies are HTTP-only and configurable for HTTPS.
- AWS credentials should come from an instance role.
- `SECRET_KEY` must be unpredictable in production.
- All GPS numeric fields and route IDs are validated.

## 15. Future Enhancements

- Real vehicle telematics and WebSocket streaming.
- Redis caching and event queues.
- SMS and push notification channels.
- Route optimization and passenger crowd levels.
- DynamoDB GSIs and server-side pagination.
- MFA and account recovery.

## 16. Conclusion

This project demonstrates a functional full-stack transport dashboard suitable for a B.Tech CSE (Data Science) academic demonstration, with a clear separation between local preview and production AWS services.
