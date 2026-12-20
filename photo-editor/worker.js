const MODEL = "@cf/black-forest-labs/flux-2-klein-9b";
const MAX_IMAGE_BYTES = 5 * 1024 * 1024;
const MAX_PROMPT_CHARS = 1800;

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" }
  });
}

function authorized(request, env) {
  const expected = env.EDITOR_API_TOKEN;
  const supplied = request.headers.get("authorization") || "";
  return Boolean(expected && supplied === `Bearer ${expected}`);
}

function clampDimension(value, fallback) {
  const n = Number(value);
  if (!Number.isInteger(n) || n < 256 || n > 1024) return fallback;
  return n;
}

function decodeBase64(value) {
  const binary = atob(value);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (request.method === "GET" && url.pathname === "/health") {
      return json({ ok: true, service: "AL Photo Editor", model: MODEL, authRequired: true });
    }

    if (url.pathname !== "/edit" || request.method !== "POST") {
      return json({ ok: false, error: "NOT_FOUND", message: "Use POST /edit or GET /health." }, 404);
    }

    if (!authorized(request, env)) {
      return json({ ok: false, error: "UNAUTHORIZED" }, 401);
    }

    if (!env.AI) {
      return json({ ok: false, error: "AI_BINDING_MISSING" }, 503);
    }

    let form;
    try {
      form = await request.formData();
    } catch {
      return json({ ok: false, error: "INVALID_MULTIPART" }, 400);
    }

    const image = form.get("image");
    const prompt = String(form.get("prompt") || "").trim();
    if (!(image instanceof File) || !image.type.startsWith("image/")) {
      return json({ ok: false, error: "IMAGE_REQUIRED", message: "Send an image field in multipart/form-data." }, 400);
    }
    if (image.size < 1 || image.size > MAX_IMAGE_BYTES) {
      return json({ ok: false, error: "IMAGE_SIZE_LIMIT", message: "Image must be smaller than 5 MB." }, 413);
    }
    if (!prompt) {
      return json({ ok: false, error: "PROMPT_REQUIRED" }, 400);
    }
    if (prompt.length > MAX_PROMPT_CHARS) {
      return json({ ok: false, error: "PROMPT_TOO_LONG", maxCharacters: MAX_PROMPT_CHARS }, 400);
    }

    // Klein 9B requires each reference image to be smaller than 512x512.
    // The calling bot should resize the uploaded photo before sending it here.
    const width = clampDimension(form.get("width"), 768);
    const height = clampDimension(form.get("height"), 1024);

    const modelForm = new FormData();
    modelForm.append("prompt",
      "Edit the supplied photograph. Follow the user's requested change precisely. " +
      "Keep the same person, identity, facial features, hair, gender presentation, skin tone, " +
      "apparent age, body proportions, pose, hands, camera framing, and all unrequested scene details. " +
      "Change only the specific elements the user asked to change. Do not add people, accessories, " +
      "logos, text, or objects unless requested. Make the edit photorealistic and naturally integrated. " +
      "User request: " + prompt
    );
    modelForm.append("input_image_0", image, image.name || "source-image.jpg");
    modelForm.append("width", String(width));
    modelForm.append("height", String(height));
    modelForm.append("guidance", "4");

    try {
      const wrapped = new Response(modelForm);
      const result = await env.AI.run(MODEL, {
        multipart: {
          body: wrapped.body,
          contentType: wrapped.headers.get("content-type")
        }
      });

      let output;
      if (result?.image instanceof Uint8Array) {
        output = result.image;
      } else if (typeof result?.image === "string") {
        output = decodeBase64(result.image);
      } else if (result?.image instanceof ArrayBuffer) {
        output = new Uint8Array(result.image);
      } else {
        console.error("Unexpected model response shape");
        return json({ ok: false, error: "EMPTY_MODEL_OUTPUT" }, 502);
      }

      return new Response(output, {
        headers: {
          "content-type": "image/png",
          "content-disposition": 'inline; filename="al-photo-edit.png"',
          "cache-control": "no-store",
          "x-editor-model": MODEL
        }
      });
    } catch (error) {
      console.error("AL Photo Editor inference failed:", error?.message || String(error));
      return json({
        ok: false,
        error: "IMAGE_EDIT_FAILED",
        message: String(error?.message || "Workers AI request failed").slice(0, 500)
      }, 502);
    }
  }
};
