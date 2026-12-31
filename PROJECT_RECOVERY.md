# FuelSense Project Recovery Guide

This file is the handoff/context document for future maintainers and AI
sessions. Read it first, then inspect the current Git state and source files:
the repository changes over time, so this document can become stale.

## Project identity and state

- **Project:** FuelSense, a fuel-station queue and station-management system.
- **Canonical repository:** `Fathe-ur-Rayan/fuelsenseFinalzed`
- **Remote:** `https://github.com/Fathe-ur-Rayan/fuelsenseFinalzed.git`
- **Primary branch:** `main`
- **Last feature push recorded before this document:** commit
  `c3078069233904291641e46d60d6ba38f0008bf0`
  (`Update FuelSense app and owner analytics`).
- **At the time this guide was prepared:** the checkout was clean at `c307806`,
  tracking `origin/main`. The repository available in this environment is a
  shallow clone: older history is not fully available locally.
- **Other related repository:** `ZuhaibAmin001/FuelSense` was reviewed for
  comparison. It is not the canonical working repository for the changes in
  this guide.

Changes described below were committed and pushed in `c307806`, except this
recovery document, which is being added afterward. Use `git log` to find its
own commit and any later pushes.

## What the system does

FuelSense has three connected parts:

1. **Flutter mobile/web client** in `fuelsense_app/`.
2. **Django REST backend** in `fuelsense_backend/`. It stores stations, queue
   readings, accounts, OTPs, employees, and transaction records in SQLite by
   default.
3. **YOLO vehicle detection scripts** in `yolo_detection/`, plus a separate
   standalone line-crossing demo at the repository root (`FuelSense.py`).

The detector posts vehicle counts to Django. Django stores timestamped queue
samples and exposes the latest station data to the app. User signup/login,
email OTPs, owner employee operations, and queue analytics also use the
backend. Firebase was removed; OTP delivery is server-side through Django's
email configuration, not Firebase.

## User-facing features and data sources

### Driver/customer app

- Welcome/role choice: `fuelsense_app/lib/screens/welcome_screen.dart`.
- Email-OTP signup and role/station selection:
  `fuelsense_app/lib/screens/signup_screen.dart`.
- Registration collects name, phone, and email, but no CNIC. Signed-in users
  can delete their account from the profile sheet.
- Login and password reset:
  `fuelsense_app/lib/screens/login_screen.dart` and
  `fuelsense_app/lib/screens/forgot_password_screen.dart`.
- Station map/list, location, station details, routing, emergency contacts,
  fuel-price display, and profile actions:
  `fuelsense_app/lib/screens/home_screen.dart`.
- Smart Route displays the latest recorded vehicle count separately from its
  projected arrival count. When trend history is insufficient it shows the
  last count and its age, and labels it as not projected.

### Station-owner app

- Owner chooses a station during signup, which only submits an ownership
  request. The account is a normal driver account until an administrator
  approves it (Django admin -> Detection -> User profiles -> action "Approve
  selected station owner requests"). Pending owners see a banner in the app;
  the dashboard, employee and transaction endpoints return 403 until approval.
- Dashboard: `fuelsense_app/lib/screens/dashboard_screen.dart`.
- Employee list/add/delete screen:
  `fuelsense_app/lib/screens/employee_screen.dart`.
- Dashboard queue analytics use `QueueStatus` samples. Monthly count is named
  **Queue Readings**, not customer visits.
- Revenue, fuel-sales, and fuel-breakdown widgets are commented out because the
  Flutter app has no transaction-entry workflow. The backend has a transaction
  model and a read endpoint, but there is no app-side way to record sales.
- Dashboard overview and transaction read endpoints enforce station ownership.
  Employee endpoints also enforce ownership.

## Queue trend and Smart Route behavior

- Detector readings are stored in `QueueStatus` with timestamps.
- `fuelsense_backend/detection/views.py::_get_trend` creates one-minute
  averages for the last two five-minute windows.
- It returns a signed rate in vehicles/minute:
  `(recent-window average - preceding-window average) / 5`.
- A trend is considered available only when each window has readings in at
  least three distinct minutes and the latest reading is no more than two
  minutes old. Otherwise the API returns `trend_available: false` and a null
  rate.
- The station endpoints return `trend_rate_per_minute` and
  `trend_available` alongside the existing trend fields.
- Station endpoints do not claim fuel availability. Current public fuel prices
  come from dated `FuelPrice` records entered by an administrator.
- The app projects queue on arrival as
  `max(0, current vehicles + rate per minute * estimated drive minutes)`.
- The existing drive estimate is approximate: straight-line distance divided
  by 0.5 km/min (about 30 km/h). It is not the OSRM road duration.
- If trend data is unavailable, the route page shows the current stored count,
  `last_updated`, and current wait instead of inventing a forecast.
- Smart Route sorts by estimated drive time plus estimated wait. The wait
  formula is a heuristic based on queue count and pump count, not measured
  service-time data.
- Trend calculations are tested for rising, falling, and insufficient-history
  cases in `fuelsense_backend/detection/tests.py`.

## Theme and Firebase history

- A black/charcoal/gold palette was applied across the Flutter screens.
  Gold is the primary accent; text on gold buttons is dark for contrast.
  White is used for primary text, with semantic red/green/amber status colors.
- Firebase was unused by the app's auth flow and has been removed:
  initialization, dependencies, Android Google Services plugin/config, and
  generated macOS/Windows plugin registrations were removed. Firebase config
  files were deleted. Django/Gmail OTP remains the auth verification flow.

## Important configuration facts and known setup traps

- `fuelsense_app/lib/services/api_service.dart` hard-codes the **hosted**
  PythonAnywhere API URL. It does not currently use the separate
  `fuelsense_app/lib/services/api_config.dart`.
- `yolo_detection/main.py` and `main_grid.py` also target the hosted backend.
  Change their backend URL to the local Django endpoint when running a local
  stack. `find_coords.py` already targets local loopback.
- A browser on the same laptop can use `http://127.0.0.1:8000/api`; an Android
  emulator must use `http://10.0.2.2:8000/api`; a physical phone needs the
  laptop's LAN IP and Django bound to `0.0.0.0`.
- Android release builds require HTTPS; local cleartext HTTP is allowed only by
  the debug manifest. The app requests foreground location only. Emergency
  contact actions open the dialer with a number prefilled; the user confirms
  whether to place the call.
- Public privacy and web account-deletion pages are in `docs/`. Configure
  GitHub Pages to publish the `docs/` folder and add the resulting URLs to the
  Play listing. The web deletion page requires the deployed backend endpoints
  and working email delivery.
- Production Django settings require `DJANGO_SECRET_KEY`, default to the
  PythonAnywhere host allowlist, restrict browser CORS to the public Pages
  origin, require configured email delivery, disable development OTP
  disclosure, and mark session/CSRF cookies secure. Set `DJANGO_ALLOWED_HOSTS`
  or `DJANGO_CORS_ALLOWED_ORIGINS` if your deployment uses other hosts.
- In-app deletion removes a user's login/profile and private verification
  codes. Station, queue-history, and employee records are retained for station
  operations until deleted by a station owner or administrator. Web deletion
  requires email verification; deletion codes expire and allow at most five
  guesses.
- `fuelsense_backend/requirements.txt` is UTF-16 LE with CRLF and does not
  include `python-dotenv`, although Django settings import it. Pip may not read
  this file as expected. Either convert it to UTF-8 and add the missing
  dependency, or install dependencies explicitly in a virtual environment.
- Python backend packages are unpinned; use a compatible Python version and
  validate the app against the installed package set.
- The `yolov8n.pt` model weights are ignored by Git (`*.pt`) and are not
  included in the repository. Ultralytics may download the model on first run;
  otherwise place the approved weights beside the script.
- `yolo_detection/main.py` captures a configured rectangle from the computer's
  screen using `mss`; it is not the RTSP-camera script. Update `STATION_ID`
  and `MONITORS` for the actual station and screen layout. `yolo_rtsp.py` is a
  separate RTSP example and contains a placeholder stream URL.
- Backend station records must exist before the detector can post counts.
  Use Django admin or the Django shell to create them and confirm the detector
  station ID matches.
- For local OTP demos, Django's default `OTP_DEV_MODE` is on and returns a
  development OTP. To deliver email, configure Gmail SMTP environment
  variables and an app password on the backend; never put the password in the
  Flutter app or this guide.
- Django settings contain development-oriented defaults (including debug,
  hosts, CORS, and a fallback secret key). Configure secure values and HTTPS
  before public deployment.
- Android release builds need a private upload keystore and the ignored
  `fuelsense_app/android/key.properties`; do not commit either.
- Flutter/Dart analysis and build were not run during the prior work because
  the SDK was unavailable in that environment. Do run them on a machine with
  Flutter installed.
- The existing widget test is Flutter scaffold test material; it has not been
  confirmed as a meaningful application test.

## Windows quick-start (local development)

Install Git, Python, Flutter, Chrome, and Android Studio/Android SDK. Verify
Flutter/Android setup:

```powershell
flutter doctor -v
flutter doctor --android-licenses
```

Clone:

```powershell
git clone https://github.com/Fathe-ur-Rayan/fuelsenseFinalzed.git
cd fuelsenseFinalzed
```

### Backend (PowerShell window 1)

```powershell
cd .\fuelsense_backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install django djangorestframework djangorestframework-simplejwt django-cors-headers whitenoise dj-database-url gunicorn psycopg2-binary python-dotenv
python manage.py migrate
python manage.py shell -c "from detection.models import Station; s, _ = Station.objects.get_or_create(name='FuelSense Demo Station', defaults={'lat': 33.6844, 'lng': 73.0479, 'address': 'Islamabad', 'total_pumps': 4}); print('Station ID:', s.id)"
$env:DETECTION_API_KEY = "local-dev-key-change-this"
$env:OTP_DEV_MODE = "True"
$env:DJANGO_DEBUG = "True"
python manage.py runserver 127.0.0.1:8000
```

Keep the station ID printed by the shell command for the detector. Backend
SQLite data is local and is not included in the GitHub checkout.

### Flutter in Chrome (PowerShell window 2)

Before running locally, edit `fuelsense_app/lib/services/api_service.dart`:
change `_base` from the hosted URL to
`http://127.0.0.1:8000/api`. The API service currently hard-codes this value,
so `--dart-define` will not override it.

```powershell
cd .\fuelsense_app
flutter pub get
flutter run -d chrome
```

### YOLO screen-capture detector (PowerShell window 3)

```powershell
cd .\fuelsense_backend
.\.venv\Scripts\Activate.ps1
python -m pip install ultralytics opencv-python mss requests
cd ..\yolo_detection
```

Edit `main.py` first: point `BACKEND_URL` to
`http://127.0.0.1:8000/api/update_queue/`, set `STATION_ID` to the created
station, and set `MONITORS[STATION_ID]` to the screen rectangle containing the
CCTV view. Then run:

```powershell
$env:DETECTION_API_KEY = "local-dev-key-change-this"
python main.py
```

The backend and detector keys must match. Press Q in the detector window to
stop it. A laptop webcam can be used via `FuelSense.py` at the repository root,
which is a standalone line-crossing demo and is not integrated with the app
backend.

### Android emulator and release artifacts

- For the Android emulator, set the Flutter API base to
  `http://10.0.2.2:8000/api`.
- For a physical device, use the laptop LAN IP, bind Django with
  `python manage.py runserver 0.0.0.0:8000`, and allow inbound port 8000 in
  Windows Firewall.
- Before building an installable/distributable app, configure the correct
  backend URL. Public distribution should use a deployed HTTPS API.
- Generate an upload keystore once and back it up securely. Configure
  `fuelsense_app/android/key.properties` using the property names expected in
  `fuelsense_app/android/app/build.gradle.kts` (`storePassword`, `keyPassword`,
  `keyAlias`, `storeFile`). This file and the keystore are ignored and must
  remain private.

```powershell
cd .\fuelsense_app
flutter clean
flutter pub get
flutter build apk --release
flutter build appbundle --release
```

Expected output paths:

- APK: `fuelsense_app/build/app/outputs/flutter-apk/app-release.apk`
- AAB: `fuelsense_app/build/app/outputs/bundle/release/app-release.aab`

## API route map

Routes are declared in `fuelsense_backend/detection/urls.py` and mounted under
`/api/` by `fuelsense_backend/backend/urls.py`.

- `POST /api/update_queue/` — detector submits station ID, vehicle count, and
  shared detection key.
- `GET /api/traffic/status/` — active stations and live queue/trend data.
- `GET /api/stations/nearby/` — nearby stations and queue data.
- `GET /api/stations/<id>/status/` — one station's current status/trend.
- `GET /api/stations/<id>/history/` — up to 24 hours of queue history.
- `GET /api/stations/list/` — station choices for signup.
- `POST /api/auth/send-otp/`, `POST /api/auth/verify-otp/` — signup OTP.
- `POST /api/auth/signup/`, `POST /api/auth/login/`,
  `GET /api/auth/profile/` — user accounts and JWT auth.
- `POST /api/auth/request-password-reset/`,
  `POST /api/auth/reset-password/` — email password reset.
- `GET /api/dashboard/<id>/overview/` — owner queue analytics; owner-only.
- `GET /api/dashboard/<id>/transactions/` — transaction read endpoint;
  owner-only, but no app transaction-entry path exists.
- `GET|POST /api/dashboard/<id>/employees/` and
  `DELETE /api/dashboard/<id>/employees/<employee_id>/` — owner employee CRUD
  operations supported by the app.

## Change and push history recorded in this work

| Commit | Change |
|---|---|
| `fae90a5` | Imported the FuelSense project source. This checkout is shallow, so this is the only earlier commit visible locally. |
| `c307806` | Updated FuelSense app and owner analytics. Added rolling queue-rate forecasts and fallback display; fixed owner dashboard data labels and ownership checks; removed Firebase; applied black/gold theme; added backend tests. Pushed to `origin/main`. |
| Recovery-document commit | Adds this file. Find exact hash with `git log -1 --oneline` after commit/push. |

The two repository versions were previously compared. The working target is
`fuelsenseFinalzed`; changes from this session were made against that repo.
No deployment to PythonAnywhere is implied by a Git push. Hosting deployments
must be performed/configured separately.

## Validation record

Before the recovery document:

- Django detection tests: **7 passed**. They covered missing detector key,
  smoothed positive/negative queue-rate behavior, insufficient history,
  owner dashboard aggregation/access, and employee add/list/delete.
- `git diff --check`: passed.
- Flutter analyze/build: not run; Flutter/Dart SDK unavailable in the editing
  environment.
- Live PythonAnywhere API and database: not verified.
- The app's current UI forecast and local Chrome run: not manually exercised.

After modifying code, rerun at least:

```powershell
cd .\fuelsense_backend
python manage.py test detection
cd ..\fuelsense_app
flutter analyze
flutter test
```

Then test the actual target (`flutter run -d chrome`, Android emulator, APK,
or AAB). Check `git status`, `git diff --check`, and this guide for accuracy
before committing/pushing.

## Complete tracked-file inventory and purpose

The paths below are the complete tracked inventory at commit `c307806` (176
files). Source/config files are described above. Platform scaffold and image
files provide Flutter's Android, iOS, macOS, Linux, Windows, and web runners,
icons, and launch assets; generated Flutter files should normally be
regenerated by Flutter tooling rather than hand-edited.

### Repository root and Flutter app core

```text
.gitignore
FuelSense.py
README.md
fuelsense_app/.gitignore
fuelsense_app/.metadata
fuelsense_app/README.md
fuelsense_app/analysis_options.yaml
fuelsense_app/devtools_options.yaml
fuelsense_app/pubspec.yaml
fuelsense_app/pubspec.lock
fuelsense_app/assets/icon/icon.png
fuelsense_app/lib/main.dart
fuelsense_app/lib/screens/dashboard_screen.dart
fuelsense_app/lib/screens/employee_screen.dart
fuelsense_app/lib/screens/forgot_password_screen.dart
fuelsense_app/lib/screens/home_screen.dart
fuelsense_app/lib/screens/login_screen.dart
fuelsense_app/lib/screens/signup_screen.dart
fuelsense_app/lib/screens/welcome_screen.dart
fuelsense_app/lib/services/api_config.dart
fuelsense_app/lib/services/api_service.dart
fuelsense_app/test/widget_test.dart
```

### Android app and resources

```text
fuelsense_app/android/.gitignore
fuelsense_app/android/app/build.gradle.kts
fuelsense_app/android/app/src/debug/AndroidManifest.xml
fuelsense_app/android/app/src/main/AndroidManifest.xml
fuelsense_app/android/app/src/main/kotlin/pk/zuhaib/fuelsense/MainActivity.kt
fuelsense_app/android/app/src/main/res/drawable-v21/launch_background.xml
fuelsense_app/android/app/src/main/res/drawable/launch_background.xml
fuelsense_app/android/app/src/main/res/mipmap-hdpi/ic_launcher.png
fuelsense_app/android/app/src/main/res/mipmap-mdpi/ic_launcher.png
fuelsense_app/android/app/src/main/res/mipmap-xhdpi/ic_launcher.png
fuelsense_app/android/app/src/main/res/mipmap-xxhdpi/ic_launcher.png
fuelsense_app/android/app/src/main/res/mipmap-xxxhdpi/ic_launcher.png
fuelsense_app/android/app/src/main/res/values-night/styles.xml
fuelsense_app/android/app/src/main/res/values/styles.xml
fuelsense_app/android/app/src/profile/AndroidManifest.xml
fuelsense_app/android/build.gradle.kts
fuelsense_app/android/gradle.properties
fuelsense_app/android/gradle/wrapper/gradle-wrapper.properties
fuelsense_app/android/settings.gradle.kts
```

### iOS app and assets

```text
fuelsense_app/ios/.gitignore
fuelsense_app/ios/Flutter/AppFrameworkInfo.plist
fuelsense_app/ios/Flutter/Debug.xcconfig
fuelsense_app/ios/Flutter/Release.xcconfig
fuelsense_app/ios/Runner.xcodeproj/project.pbxproj
fuelsense_app/ios/Runner.xcodeproj/project.xcworkspace/contents.xcworkspacedata
fuelsense_app/ios/Runner.xcodeproj/project.xcworkspace/xcshareddata/IDEWorkspaceChecks.plist
fuelsense_app/ios/Runner.xcodeproj/project.xcworkspace/xcshareddata/WorkspaceSettings.xcsettings
fuelsense_app/ios/Runner.xcodeproj/xcshareddata/xcschemes/Runner.xcscheme
fuelsense_app/ios/Runner.xcworkspace/contents.xcworkspacedata
fuelsense_app/ios/Runner.xcworkspace/xcshareddata/IDEWorkspaceChecks.plist
fuelsense_app/ios/Runner.xcworkspace/xcshareddata/WorkspaceSettings.xcsettings
fuelsense_app/ios/Runner/AppDelegate.swift
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Contents.json
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-1024x1024@1x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-20x20@1x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-20x20@2x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-20x20@3x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-29x29@1x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-29x29@2x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-29x29@3x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-40x40@1x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-40x40@2x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-40x40@3x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-50x50@1x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-50x50@2x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-57x57@1x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-57x57@2x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-60x60@2x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-60x60@3x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-72x72@1x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-72x72@2x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-76x76@1x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-76x76@2x.png
fuelsense_app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-83.5x83.5@2x.png
fuelsense_app/ios/Runner/Assets.xcassets/LaunchImage.imageset/Contents.json
fuelsense_app/ios/Runner/Assets.xcassets/LaunchImage.imageset/LaunchImage.png
fuelsense_app/ios/Runner/Assets.xcassets/LaunchImage.imageset/LaunchImage@2x.png
fuelsense_app/ios/Runner/Assets.xcassets/LaunchImage.imageset/LaunchImage@3x.png
fuelsense_app/ios/Runner/Assets.xcassets/LaunchImage.imageset/README.md
fuelsense_app/ios/Runner/Base.lproj/LaunchScreen.storyboard
fuelsense_app/ios/Runner/Base.lproj/Main.storyboard
fuelsense_app/ios/Runner/Info.plist
fuelsense_app/ios/Runner/Runner-Bridging-Header.h
fuelsense_app/ios/Runner/SceneDelegate.swift
fuelsense_app/ios/RunnerTests/RunnerTests.swift
```

### Linux, macOS, web, and Windows runners

```text
fuelsense_app/linux/.gitignore
fuelsense_app/linux/CMakeLists.txt
fuelsense_app/linux/flutter/CMakeLists.txt
fuelsense_app/linux/flutter/generated_plugin_registrant.cc
fuelsense_app/linux/flutter/generated_plugin_registrant.h
fuelsense_app/linux/flutter/generated_plugins.cmake
fuelsense_app/linux/runner/CMakeLists.txt
fuelsense_app/linux/runner/main.cc
fuelsense_app/linux/runner/my_application.cc
fuelsense_app/linux/runner/my_application.h
fuelsense_app/macos/.gitignore
fuelsense_app/macos/Flutter/Flutter-Debug.xcconfig
fuelsense_app/macos/Flutter/Flutter-Release.xcconfig
fuelsense_app/macos/Flutter/GeneratedPluginRegistrant.swift
fuelsense_app/macos/Runner.xcodeproj/project.pbxproj
fuelsense_app/macos/Runner.xcodeproj/project.xcworkspace/xcshareddata/IDEWorkspaceChecks.plist
fuelsense_app/macos/Runner.xcodeproj/xcshareddata/xcschemes/Runner.xcscheme
fuelsense_app/macos/Runner.xcworkspace/contents.xcworkspacedata
fuelsense_app/macos/Runner.xcworkspace/xcshareddata/IDEWorkspaceChecks.plist
fuelsense_app/macos/Runner/AppDelegate.swift
fuelsense_app/macos/Runner/Assets.xcassets/AppIcon.appiconset/Contents.json
fuelsense_app/macos/Runner/Assets.xcassets/AppIcon.appiconset/app_icon_1024.png
fuelsense_app/macos/Runner/Assets.xcassets/AppIcon.appiconset/app_icon_128.png
fuelsense_app/macos/Runner/Assets.xcassets/AppIcon.appiconset/app_icon_16.png
fuelsense_app/macos/Runner/Assets.xcassets/AppIcon.appiconset/app_icon_256.png
fuelsense_app/macos/Runner/Assets.xcassets/AppIcon.appiconset/app_icon_32.png
fuelsense_app/macos/Runner/Assets.xcassets/AppIcon.appiconset/app_icon_512.png
fuelsense_app/macos/Runner/Assets.xcassets/AppIcon.appiconset/app_icon_64.png
fuelsense_app/macos/Runner/Base.lproj/MainMenu.xib
fuelsense_app/macos/Runner/Configs/AppInfo.xcconfig
fuelsense_app/macos/Runner/Configs/Debug.xcconfig
fuelsense_app/macos/Runner/Configs/Release.xcconfig
fuelsense_app/macos/Runner/Configs/Warnings.xcconfig
fuelsense_app/macos/Runner/DebugProfile.entitlements
fuelsense_app/macos/Runner/Info.plist
fuelsense_app/macos/Runner/MainFlutterWindow.swift
fuelsense_app/macos/Runner/Release.entitlements
fuelsense_app/macos/RunnerTests/RunnerTests.swift
fuelsense_app/web/favicon.png
fuelsense_app/web/icons/Icon-192.png
fuelsense_app/web/icons/Icon-512.png
fuelsense_app/web/icons/Icon-maskable-192.png
fuelsense_app/web/icons/Icon-maskable-512.png
fuelsense_app/web/index.html
fuelsense_app/web/manifest.json
fuelsense_app/windows/.gitignore
fuelsense_app/windows/CMakeLists.txt
fuelsense_app/windows/flutter/CMakeLists.txt
fuelsense_app/windows/flutter/generated_plugin_registrant.cc
fuelsense_app/windows/flutter/generated_plugin_registrant.h
fuelsense_app/windows/flutter/generated_plugins.cmake
fuelsense_app/windows/runner/CMakeLists.txt
fuelsense_app/windows/runner/Runner.rc
fuelsense_app/windows/runner/flutter_window.cpp
fuelsense_app/windows/runner/flutter_window.h
fuelsense_app/windows/runner/main.cpp
fuelsense_app/windows/runner/resource.h
fuelsense_app/windows/runner/resources/app_icon.ico
fuelsense_app/windows/runner/runner.exe.manifest
fuelsense_app/windows/runner/utils.cpp
fuelsense_app/windows/runner/utils.h
fuelsense_app/windows/runner/win32_window.cpp
fuelsense_app/windows/runner/win32_window.h
```

### Django backend and YOLO scripts

```text
fuelsense_backend/.gitignore
fuelsense_backend/Procfile
fuelsense_backend/backend/__init__.py
fuelsense_backend/backend/asgi.py
fuelsense_backend/backend/settings.py
fuelsense_backend/backend/urls.py
fuelsense_backend/backend/wsgi.py
fuelsense_backend/detection/__init__.py
fuelsense_backend/detection/admin.py
fuelsense_backend/detection/apps.py
fuelsense_backend/detection/migrations/0001_initial.py
fuelsense_backend/detection/migrations/0002_employee.py
fuelsense_backend/detection/migrations/0003_userprofile_email.py
fuelsense_backend/detection/migrations/0004_otprecord_email_otprecord_purpose_and_more.py
fuelsense_backend/detection/migrations/__init__.py
fuelsense_backend/detection/models.py
fuelsense_backend/detection/otp_service.py
fuelsense_backend/detection/tests.py
fuelsense_backend/detection/urls.py
fuelsense_backend/detection/views.py
fuelsense_backend/manage.py
fuelsense_backend/requirements.txt
yolo_detection/find_coords.py
yolo_detection/main.py
yolo_detection/main_grid.py
yolo_detection/yolo_rtsp.py
```

### Files intentionally not tracked

`.gitignore` excludes local secrets/config and generated data such as `.env`,
SQLite databases, Python bytecode, Flutter build output, Android signing files,
and `*.pt` YOLO model weights. Obtain or create local copies as required; never
add credentials, private signing keys, real Gmail app passwords, or production
detection keys to Git or this recovery guide.

## Pre-release review fixes

- **Owner approval.** `UserProfile.owner_approved` (migration `0006`). Only
  approved owners pass `_user_owns_station`; login/profile/signup responses set
  `is_station_owner` / `owned_station_id` only for approved owners and add
  `owner_status` (`NONE`, `PENDING`, `APPROVED`). After migrating, existing
  owner accounts are pending until approved in the admin.
- **Stale queue data.** Station endpoints return `live`, `data_status`
  (`LIVE`, `STALE`, `NO_DATA`) and `data_age_seconds`. A station whose newest
  reading is older than `LIVE_DATA_MAX_AGE_SECONDS` (default 300) reports
  `status: UNKNOWN` and `wait_minutes: null`; the app shows "No live data" and
  leaves it out of Smart Route ranking.
- **Fuel price source.** Every price returned by `/api/fuel-prices/current/`
  has a `source_url` (its own notification, else `OFFICIAL_FUEL_PRICE_URL`),
  an `is_current` flag (older than `FUEL_PRICE_MAX_AGE_DAYS` is flagged), and
  the response carries a disclaimer. The admin only accepts https links on
  `ogra.org.pk` or `.gov.pk`.
- **Package name.** `applicationId` and `namespace` are `pk.zuhaib.fuelsense`;
  `MainActivity` lives in `pk/zuhaib/fuelsense`. iOS/macOS bundle IDs still use
  the template value and need changing before any App Store release.
