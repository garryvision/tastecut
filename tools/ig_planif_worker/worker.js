// Publie à la date prévue les Reels d'essai déposés par tools/ig_planif.py, Mac éteint.
// Une préparation Meta expire en 24 h et l'API n'a pas de paramètre de date : tout se fait donc le jour J, en plusieurs réveils.
// planifie -> envoye (Meta récupère la vidéo) -> publication -> done/. Mode essai uniquement.
const GRAPH = "https://graph.facebook.com/v27.0";
const TRIAL_PARAMS = JSON.stringify({ graduation_strategy: "MANUAL" });
const MAX_JOBS_PER_TICK = 3; // le plan gratuit limite les appels par exécution ; la file est triée par date
const LINK_SECONDS = 3600;
const MAX_LATE_MS = 6 * 3600 * 1000; // au-delà, on ne publie pas à une heure que le créateur n'a pas choisie
const MAX_PROCESSING_MS = 2 * 3600 * 1000;
const JOBS = "jobs/";
const DONE = "done/";

class RetryLater extends Error {}

// The Instagram account id is a setting of each Worker (`npx wrangler secret put IG_USER_ID`), never a constant in the code:
// one Worker per account (docs/how-to/publish-to-instagram.md, "Several accounts").
function accountId(env) {
  if (!env.IG_USER_ID) throw new Error("IG_USER_ID manquant : npx wrangler secret put IG_USER_ID (docs/how-to/publish-to-instagram.md)");
  return env.IG_USER_ID;
}

async function graph(path, token, options = {}) {
  let response;
  try {
    response = await fetch(`${GRAPH}/${path}`, { ...options, headers: { Authorization: `Bearer ${token}` } });
  } catch (error) {
    throw new RetryLater(`réseau : ${error.message}`);
  }
  const text = await response.text();
  if (response.status >= 500) throw new RetryLater(`Meta HTTP ${response.status}`);
  if (!response.ok) throw new Error(`Meta HTTP ${response.status} : ${text.slice(0, 300)}`);
  return JSON.parse(text);
}

async function alert(env, title, message) {
  try {
    await fetch("https://ntfy.sh", { method: "POST", body: JSON.stringify({ topic: env.NTFY_TOPIC, title, message }) });
  } catch (error) {
    console.error(`alerte non envoyée : ${error.message}`);
  }
}

const encoder = new TextEncoder();
const hex = (bytes) => [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, "0")).join("");

async function hmac(key, message) {
  const imported = await crypto.subtle.importKey("raw", key, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return crypto.subtle.sign("HMAC", imported, encoder.encode(message));
}

// Même signature que presign() dans tools/ig_r2.py, déjà acceptée par Meta.
async function presignedGet(objectKey, env) {
  const stamp = new Date().toISOString().replace(/[-:]|\.\d{3}/g, "");
  const day = stamp.slice(0, 8);
  const host = `${env.R2_ACCOUNT}.r2.cloudflarestorage.com`;
  const scope = `${day}/auto/s3/aws4_request`;
  const path = `/${env.BUCKET_NAME}/${objectKey.split("/").map(encodeURIComponent).join("/")}`;
  const query = [["X-Amz-Algorithm", "AWS4-HMAC-SHA256"], ["X-Amz-Credential", `${env.R2_ACCESS_KEY}/${scope}`], ["X-Amz-Date", stamp],
    ["X-Amz-Expires", String(LINK_SECONDS)], ["X-Amz-SignedHeaders", "host"]]
    .map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
  const canonical = ["GET", path, query, `host:${host}`, "", "host", "UNSIGNED-PAYLOAD"].join("\n");
  const digest = hex(await crypto.subtle.digest("SHA-256", encoder.encode(canonical)));
  const toSign = ["AWS4-HMAC-SHA256", stamp, scope, digest].join("\n");
  let key = encoder.encode(`AWS4${env.R2_SECRET}`);
  for (const part of [day, "auto", "s3", "aws4_request"]) key = await hmac(key, part);
  return `https://${host}${path}?${query}&X-Amz-Signature=${hex(await hmac(key, toSign))}`;
}

const save = (env, key, job) => env.REELS.put(key, JSON.stringify(job));

// Range le travail, retire les fichiers et prévient le créateur. Le travail reste dans done/ pour tools/ig_planif.py synchro.
async function close(env, key, job, etat, title, message) {
  Object.assign(job, { etat, termine_le: new Date().toISOString(), detail: message });
  await save(env, `${DONE}${job.code}.json`, job);
  await env.REELS.delete([key, job.video_key, ...(job.cover_key ? [job.cover_key] : [])]);
  await alert(env, title, `${job.titre} (${job.paris}) : ${message}`);
}

async function assertUnchanged(env, objectKey, md5) {
  const head = await env.REELS.head(objectKey);
  if (!head) throw new Error(`fichier absent du dépôt : ${objectKey}`);
  if (head.etag !== md5) throw new Error(`fichier différent de la version validée : ${objectKey}`);
}

async function start(env, key, job) {
  await assertUnchanged(env, job.video_key, job.video_md5);
  if (job.cover_key) await assertUnchanged(env, job.cover_key, job.cover_md5);
  const fields = { media_type: "REELS", caption: job.caption, trial_params: TRIAL_PARAMS, video_url: await presignedGet(job.video_key, env) };
  if (job.cover_key) fields.cover_url = await presignedGet(job.cover_key, env);
  else fields.thumb_offset = String(job.thumb_offset_ms);
  if (job.audio_configuration) fields.audio_configuration = job.audio_configuration; // son de la bibliothèque (13/12/2026)
  if (job.collaborators) fields.collaborators = job.collaborators;
  const container = await graph(`${accountId(env)}/media`, env.IG_TOKEN, { method: "POST", body: new URLSearchParams(fields) });
  Object.assign(job, { etat: "envoye", container_id: container.id, envoye_le: Date.now() });
  await save(env, key, job);
}

async function publish(env, key, job) {
  job.etat = "publication"; // écrit avant l'appel : un Reel ne doit jamais partir deux fois
  await save(env, key, job);
  let media;
  try {
    media = await graph(`${accountId(env)}/media_publish`, env.IG_TOKEN, { method: "POST", body: new URLSearchParams({ creation_id: job.container_id }) });
  } catch (error) {
    await close(env, key, job, "a_verifier", "Reel à vérifier", `réponse incertaine de Meta, regarde ton profil : ${error.message}`);
    return;
  }
  job.media_id = media.id;
  try {
    const details = await graph(`${media.id}?fields=permalink,timestamp,is_shared_to_feed`, env.IG_TOKEN);
    Object.assign(job, { lien: details.permalink, publie_le: details.timestamp, is_shared_to_feed: details.is_shared_to_feed });
  } catch (error) {
    console.error(`lecture après publication : ${error.message}`);
  }
  const trial = job.is_shared_to_feed === false;
  await close(env, key, job, "publie", trial ? "Reel d'essai publié" : "⚠️ Vérifie ce Reel tout de suite",
    `${trial ? "à confirmer dans l'app" : `peut-être PAS en essai (is_shared_to_feed = ${job.is_shared_to_feed})`} ${job.lien || job.media_id}`);
}

async function check(env, key, job) {
  const state = await graph(`${job.container_id}?fields=status_code`, env.IG_TOKEN);
  if (state.status_code === "FINISHED") return publish(env, key, job);
  if (["ERROR", "EXPIRED"].includes(state.status_code)) throw new Error(`préparation Meta en échec : ${state.status_code}`);
  if (Date.now() - job.envoye_le > MAX_PROCESSING_MS) throw new Error("traitement Meta trop long");
}

async function advance(env, key, job) {
  if (job.etat === "publication") {
    return close(env, key, job, "a_verifier", "Reel à vérifier", "publication interrompue, regarde ton profil");
  }
  if (job.etat === "envoye") return check(env, key, job);
  if (Date.now() - job.date_epoch * 1000 > MAX_LATE_MS) throw new Error("plus de 6 h de retard : non publié");
  return start(env, key, job);
}

async function tick(env) {
  try {
    accountId(env); // before any job: a missing setting must not close jobs as failed
  } catch (error) {
    await alert(env, "Worker de planification mal réglé", `${error.message} : aucun Reel ne partira avant ce réglage`);
    throw error;
  }
  const { objects } = await env.REELS.list({ prefix: JOBS, limit: MAX_JOBS_PER_TICK });
  for (const { key } of objects) {
    if (Number(key.slice(JOBS.length).split("-")[0]) * 1000 > Date.now()) continue;
    const object = await env.REELS.get(key);
    if (!object) continue;
    const job = await object.json();
    try {
      await advance(env, key, job);
    } catch (error) {
      if (error instanceof RetryLater) console.warn(`${job.code} : nouvel essai au prochain réveil, ${error.message}`);
      else await close(env, key, job, "echec", "Reel non publié", error.message);
    }
  }
}

export default {
  async scheduled(_event, env, ctx) { ctx.waitUntil(tick(env)); },
  async fetch() { return new Response("non", { status: 404 }); },
};
