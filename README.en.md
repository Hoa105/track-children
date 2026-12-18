<h1 align="center">
  <img src="mobile/android/app/src/main/res/mipmap-xxxhdpi/ic_launcher.png" alt="" width="40" height="40">
  Bé Lớn Khôn
</h1>

[Tiếng Việt](README.md)

**Bé Lớn Khôn** is an app for parents and caregivers of young children. It brings vaccination schedules, growth measurements, and daily journal entries into one profile so families can follow their child's development over time.

## Key features

- **Track health** with growth charts, vaccination schedules, and a teething log.
- **Support development** with developmental assessments and age-appropriate activity suggestions.
- **Keep a journal** with notes, photos, and videos. Parents can submit activity videos for AI-generated observations and suggestions for what to try next.
- **Share caregiving** by granting access to a child's profile and receiving reminders in the app.

## Quick start

On Windows, install Docker Desktop with Docker Compose 2.24.4 or later and Python 3. To set up the local environment for the first time, open PowerShell at the repository root and run the following commands.

```powershell
.\track.ps1 setup
.\track.ps1 migrate -ApproveAuthCompaction
.\track.ps1 start
```

Once the services are running, open [Admin Web](http://127.0.0.1:15173) or check the [API health endpoint](http://127.0.0.1:18000/health).

| Task | Command |
| --- | --- |
| Check local service status | `.\track.ps1 status` |
| View backend logs | `.\track.ps1 logs backend` |
| Stop the local environment | `.\track.ps1 stop` |
| Build and install the local APK | `.\track.ps1 apk` |
| Build and install the release APK | `.\track.ps1 apk -Release` |

Building and installing an APK requires Flutter, the Android SDK, and ADB. See the [deployment guide](docs/DEPLOYMENT_GUIDE.md) for production configuration and direct video uploads.

## System components

| Component | Technology | Role |
| --- | --- | --- |
| [Mobile app](mobile/README.md) | Flutter, Dart | App for parents and caregivers |
| [Admin Web](admin-web/README.md) | React, Vite | Administration interface |
| [Backend](backend/README.md) | FastAPI, PostgreSQL, MinIO | API, authentication, profiles, and journal file storage |
| [AI Service](ai-service/README.md) | FastAPI, MediaPipe, ONNX Runtime | Processes queued videos and generates observations |

See also the [architecture overview](docs/architecture/README.md), [API documentation](docs/api/README.md), and [app color palette](docs/APP_COLORS.md).
