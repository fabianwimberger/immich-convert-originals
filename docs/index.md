---
icon: lucide/house
hide:
  - navigation
  - toc
  - path
---

<div class="hero" markdown>
<div class="hero__text" markdown>

# Make your Immich library smaller

A web app that converts the originals in Immich to JPEG XL, HEIC or AVIF, and videos to AV1 or HEVC. Try it as a dry run first.

[Get started](getting-started/install.md){ .md-button .md-button--primary }
[How it works](guide/how-it-works.md){ .md-button }

</div>
<div class="hero__media">
<video class="only-light" src="assets/demo-light.mp4" poster="assets/poster-light.webp" autoplay muted loop playsinline controls aria-label="The converter is started with Docker Compose, four photos are selected in the web app, a dry run lists their size before and after, and they are converted to AVIF"></video>
<video class="only-dark" src="assets/demo-dark.mp4" poster="assets/poster-dark.webp" autoplay muted loop playsinline controls aria-label="The converter is started with Docker Compose, four photos are selected in the web app, a dry run lists their size before and after, and they are converted to AVIF"></video>
</div>
</div>

<div class="grid cards" markdown>

-   :lucide-images: **Pick what to convert**

    ---

    The whole library, an album, a date range or a selection from the asset browser.

-   :lucide-eye: **Dry run first**

    ---

    See what a run would do, then apply it with the same settings.

-   :lucide-tags: **Metadata stays**

    ---

    EXIF, GPS, favorite, rating, albums and live photo links move to the new asset.

-   :lucide-history: **Run history**

    ---

    A result for every asset, retry of failures and CSV export.

</div>

## Quick start

```bash
mkdir -p immich-converter/data && cd immich-converter
docker run -d \
  --name immich-library-converter \
  --restart unless-stopped \
  -p 8000:8000 \
  -v ./data:/app/data \
  ghcr.io/fabianwimberger/immich-convert-originals:latest
```

Open `http://localhost:8000` and connect it to Immich v3.2 or newer. Details are under [Installation](getting-started/install.md).

!!! warning "Back up first"
    Upload mode deletes originals after conversion. They stay in Immich's trash for 30 days by default. Test on a small selection. The web UI has no login, so keep it on a trusted network. See [Safety and security](guide/safety.md).

## A closer look

=== "Browse"

    ![Asset browser with four photos selected](assets/dashboard-light.webp#only-light)
    ![Asset browser with four photos selected](assets/dashboard-dark.webp#only-dark)

=== "Dry run"

    ![Finished dry run with the size before and after for each file](assets/dry-run-light.webp#only-light)
    ![Finished dry run with the size before and after for each file](assets/dry-run-dark.webp#only-dark)

=== "In Immich"

    <div class="grid" markdown>

    ![Immich info panel before conversion: a 2.1 MiB JPEG in the album Lake trip](assets/immich-before-light.webp#only-light){ width="330" }
    ![Immich info panel before conversion: a 2.1 MiB JPEG in the album Lake trip](assets/immich-before-dark.webp#only-dark){ width="330" }

    ![Immich info panel after conversion: a 908 KiB AVIF with the same date and camera data, still in Lake trip](assets/immich-after-light.webp#only-light){ width="330" }
    ![Immich info panel after conversion: a 908 KiB AVIF with the same date and camera data, still in Lake trip](assets/immich-after-dark.webp#only-dark){ width="330" }

    </div>

=== "History"

    ![List of past runs with their results](assets/history-light.webp#only-light)
    ![List of past runs with their results](assets/history-dark.webp#only-dark)

=== "Phone"

    ![Asset browser on a phone](assets/phone-light.webp#only-light){ .phone }
    ![Asset browser on a phone](assets/phone-dark.webp#only-dark){ .phone }

<p class="fine">Screenshots and video show a test Immich library of public domain photos. Independent project, not affiliated with Immich.</p>
