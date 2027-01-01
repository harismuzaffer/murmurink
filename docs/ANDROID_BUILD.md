# Building and installing the Android app

Needed: JDK 21 (`JAVA_HOME`), the Android SDK (`ANDROID_HOME`: platform 37, build-tools 36), and the engine that
`android/engine/README.md` tells how to build (`uv run python android/engine/build.py`). Both commands in the folder `android/`.

- **Build:** `./gradlew assembleDebug` gives `app/build/outputs/apk/debug/app-debug.apk`, for phones (arm64).
- **Install by cable:** `./gradlew installDebug`. On the phone first: Settings, About phone, tap "Build number" seven times; then
  System, Developer options, switch on "USB debugging", connect the cable, and allow this computer.

Installing again keeps texts and handwritings. Uninstalling deletes them: save a backup first.
The debug build is signed with this computer's own debug key. A build from another computer cannot replace it without uninstalling.
How far the recogniser is behind the speaker: `adb logcat -s Murmurink`. Only numbers are there, never what was said.

**Tests** run on a phone in an app of their own ("Murmurink check"), beside the user's: `./gradlew installCheck installCheckAndroidTest`,
then `KHATT_DEVICE=<phone> uv run pytest tests/android/app` in the project folder; `adb devices` names the phone.
