# AL Photo Editor

A standalone Cloudflare Worker image-editing service for the Telegram AI bot.

## Model

Uses Cloudflare Workers AI:
`@cf/black-forest-labs/flux-2-klein-9b`

The model supports reference-image editing. Cloudflare requires every input reference image to be smaller than 512x512 pixels. The calling bot must resize the image before sending it.

## Deploy

1. In Cloudflare, create a Worker named `al-photo-editor`.
2. Upload the contents of this folder, or deploy this folder with Wrangler.
3. Enable the Workers AI binding named `AI`.
4. Add a Worker secret named `EDITOR_API_TOKEN` with a long random value.
5. Deploy and test `GET /health`.

## API

Send `POST /edit` with:
- Header: `Authorization: Bearer YOUR_EDITOR_API_TOKEN`
- Content-Type: `multipart/form-data`
- `image`: source image file (under 5 MB; image dimensions under 512x512)
- `prompt`: requested edit (up to 1800 characters)
- `width` and `height`: optional output dimensions (256–1024; defaults 768x1024)

Success returns a PNG image. Errors return JSON.

## Free-tier note

Workers AI has a shared daily free allocation of 10,000 Neurons. FLUX.2 Klein 9B uses substantially more Neurons per image than the 4B model, so the number of free edits per day is limited and depends on image/output dimensions. No unlimited free usage is promised.
