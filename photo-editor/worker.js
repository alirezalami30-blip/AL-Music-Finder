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
    const identityFirstInstructions = [
      "TASK: Perform a faithful edit of the provided real photograph, not a new image inspired by it.",
      "PRIORITY 1 — PERSON IDENTITY: The person in the result must remain the very same individual shown in the input photo. Treat identity preservation as more important than style, fashion, beauty, or creative interpretation.",
      "FACE PRESERVATION: Preserve the original face as closely as possible. Do not redesign, regenerate, beautify, idealize, stylize, age, de-age, or reinterpret it.",
      "Keep the original face shape, head shape, forehead, hairline, eyebrows, eye shape and spacing, eyelids, nose bridge and tip, nostrils, cheeks, cheekbones, lips, mouth width, teeth if visible, jawline, chin, ears, and all distinctive facial proportions.",
      "Keep the original expression, gaze direction, head angle, and natural asymmetries. Do not make the person look like a model, celebrity, or a different person.",
      "Keep the original skin tone and undertone, natural skin texture, freckles, moles, marks, and other visible identifying details. Do not apply face smoothing or artificial makeup unless explicitly requested.",
      "Keep the same apparent age and gender presentation. Never change either as an unintended side effect.",
      "PRIORITY 2 — LOCAL EDIT ONLY: Change only the object, clothing, accessory, or background explicitly named in the user's request. Everything else is protected and should remain as close to the source as possible.",
      "If clothing is requested, edit the clothing only. Keep the person's face, hair, neck, body shape, pose, hands, and background unchanged unless the user separately asks for those changes.",
      "If the background is requested, replace or edit the background only. Do not alter the person, their outline, face, hair, clothing, pose, or proportions.",
      "If hair is explicitly requested, change only the hairstyle or hair color requested; do not change the face, hairline identity, age, or expression.",
      "If an accessory is requested, add or change only that accessory. Do not invent extra jewelry, glasses, hats, logos, or objects.",
      "COMPOSITION LOCK: Preserve camera angle, perspective, crop, framing, subject position, distance, pose, posture, body proportions, hand position, and number of people.",
      "LIGHTING AND REALISM: Keep the original lighting direction, shadows, color balance, and photographic texture unless the requested edit requires a natural adjustment. Make edited areas blend realistically with the untouched photo.",
      "STRICT DO-NOT-CHANGE LIST: No face swap, no identity substitution, no facial reconstruction, no face morphing, no expression change, no eye-color change, no skin-tone shift, no gender change, no age change, no body reshaping, no extra fingers, no missing fingers, no duplicate limbs, no added people, and no unrelated scene changes.",
      "Do not crop, rotate, mirror, or reframe the photograph unless explicitly requested.",
      "Do not add text, watermark, signature, border, collage layout, or illustration effects unless explicitly requested.",
      "Interpret the user's request narrowly. Do not add creative improvements that were not requested. When a requested change conflicts with preserving identity, preserve the identity and make the smallest possible requested change.",
      "OUTPUT: A natural, photorealistic edit that still clearly depicts the same person and preserves all unrequested details from the original photograph.",
      "USER'S SPECIFIC EDIT REQUEST (the only intended change): " + prompt
    ].join("\\n"); 
    modelForm.append("prompt", identityFirstInstructions);
    modelForm.append("input_image_0", image, image.name || "source-image.jpg");
    modelForm.append("width", String(width));
    modelForm.append("height", String(height));
    modelForm.append("guidance", "5");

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
