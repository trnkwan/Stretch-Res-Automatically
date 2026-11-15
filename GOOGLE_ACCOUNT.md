# Google account backups

Create a dedicated Google Cloud project, enable the Google Drive API, configure the OAuth consent screen with the Drive app-data scope, and create a **Desktop app** OAuth client. If the consent screen is in Testing, add your Google account as a test user.

Download the Desktop client JSON and place it at `%LOCALAPPDATA%\VASR\google-oauth.json` on each machine. Keep it outside the repository. Open **Tuning → Account → Sign in with Google**. Login automatically uploads a new copy of your presets, hotkeys and theme to the app's private Drive storage. Wallpaper paths and Spotify credentials stay local.

Choose a backup and click **Restore selected**, then reopen VASR. CHECK RES runs at startup. Closing the account dialog or signing out discards the in-memory session.
