# KeyChain Video Studio (prototype)

Cloud converter prototype for ESP32-C3 SH1106 128x64. Output format is raw monochrome 1-bit frames, 1024 bytes/frame, matching the existing LittleFS player format.

## Deploy to Render
1. Create a GitHub repository and upload the contents of this folder (not the folder itself).
2. In Render, create **New > Blueprint** and select that repository. Render reads `render.yaml` and builds the Docker image with FFmpeg.
3. Wait for deployment, then open the generated `https://...onrender.com` URL.
4. The first free-tier request may be slow after the service sleeps. Check current Render free-plan limits before relying on it for continuous use.

## Supported inputs
- Local video upload (max 80 MB; conversion duration max 45 seconds).
- Direct public HTTPS video URL. Platform share URLs are not guaranteed. No login, DRM, paywall, or platform restriction bypass is implemented.

## Output
- `keychain_video.bin`
- 128x64 monochrome, 1 bit/pixel, 1024 bytes/frame.
- FPS is limited to 1-20; maximum 450 frames.

## Security note
`render.yaml` generates a `KEYCHAIN_API_KEY` secret for API requests. The web page includes an API Key field. Copy the `KEYCHAIN_API_KEY` value from Render Environment and paste it into that field before converting. Keep the key private. Do not use this prototype to process private or sensitive videos.

## Important limitations
This prototype downloads the converted BIN to the browser. It does not yet push video remotely to the ESP32 over the internet. Upload the downloaded BIN through the existing local ESP32 page at `http://192.168.4.1` while connected to `KeyChain-Eye`. Remote device delivery is a separate next step.
