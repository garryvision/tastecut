// Relevé quotidien des Reels récents, même Mac éteint. Le relevé complet reste sur le Mac (tools/ig_stats.py),
// qui importe ces photos datées au passage (tools/ig_cloud.py). Le plan gratuit limite les appels par exécution.
const GRAPH = "https://graph.facebook.com/v27.0";
const METRICS = { views: "vues", reach: "portee", likes: "likes", comments: "commentaires", saved: "enregistrements", shares: "partages",
  ig_reels_avg_watch_time: "temps_moyen_ms", ig_reels_video_view_total_time: "temps_total_ms", reels_skip_rate: "saut_pct", reposts: "reposts" };
const RECENT_DAYS = 14;
const MAX_REELS = 25; // 1 liste + 25 Reels + 21 appels du compte : sous la limite d'appels du plan gratuit
const PERIOD_DAYS = 29;
const TOTALS = ["reach", "views", "accounts_engaged", "total_interactions", "likes", "comments", "saves", "shares",
  "replies", "reposts", "profile_views", "website_clicks", "profile_links_taps"];
const BREAKDOWNS = { vues_par_format: ["views", "media_product_type"], portee_par_format: ["reach", "media_product_type"],
  portee_par_relation: ["reach", "follow_type"], vues_par_relation: ["views", "follow_type"], suivis: ["follows_and_unfollows", "follow_type"] };
const TITLE_LENGTH = 60;
const DEFAULT_ZONE = "Europe/Paris"; // TASTECUT_TZ in wrangler.toml [vars] for another zone

// The Instagram account id is a setting of each Worker (`npx wrangler secret put IG_USER_ID`), never a constant in the code:
// one Worker per account (docs/how-to/publish-to-instagram.md, "Several accounts").
function accountId(env) {
  if (!env.IG_USER_ID) throw new Error("IG_USER_ID manquant : npx wrangler secret put IG_USER_ID (docs/how-to/publish-to-instagram.md)");
  return env.IG_USER_ID;
}

async function graph(path, params, token) {
  const response = await fetch(`${GRAPH}/${path}?${new URLSearchParams(params)}`, { headers: { Authorization: `Bearer ${token}` } });
  if (!response.ok) throw new Error(`HTTP ${response.status} sur ${path.split("/").pop()}`);
  return response.json();
}

function localMinute(date, zone) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("fr-FR", { timeZone: zone || DEFAULT_ZONE, year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(date).map((x) => [x.type, x.value]));
  return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`;
}

async function row(reel, moment, token) {
  const base = { releve: moment, media_id: reel.id, publie_le: reel.timestamp.slice(0, 10), lien: reel.permalink, publie_a: reel.timestamp,
    titre: (reel.caption || "").replace(/\s+/g, " ").trim().slice(0, TITLE_LENGTH) };
  for (const label of Object.values(METRICS)) base[label] = "";
  try {
    const { data } = await graph(`${reel.id}/insights`, { metric: Object.keys(METRICS).join(",") }, token);
    for (const item of data) base[METRICS[item.name]] = String(item.values[0].value);
  } catch (error) {
    base.erreur = String(error.message);
  }
  return base;
}

function period() {
  const now = Math.floor(Date.now() / 1000);
  return { period: "day", since: String(now - PERIOD_DAYS * 86400), until: String(now) };
}

// Une métrique refusée reste absente, jamais à zéro, et ne prive pas le relevé des autres.
const quietly = (promise) => promise.catch(() => null);

async function account(token, IG_USER_ID) {
  const total = (metric) => quietly(graph(`${IG_USER_ID}/insights`, { ...period(), metric, metric_type: "total_value" }, token)
    .then((r) => [metric, r.data[0].total_value.value]));
  const split = ([label, [metric, breakdown]]) => quietly(graph(`${IG_USER_ID}/insights`, { ...period(), metric, metric_type: "total_value", breakdown }, token)
    .then((r) => [label, Object.fromEntries(r.data[0].total_value.breakdowns[0].results.map((x) => [x.dimension_values[0], x.value]))]));
  const daily = (metric, column) => quietly(graph(`${IG_USER_ID}/insights`, { ...period(), metric }, token)
    .then((r) => r.data[0].values.map((v) => [v.end_time.slice(0, 10), column, String(v.value)])));
  const [profile, totals, splits, gained, reach] = await Promise.all([
    quietly(graph(IG_USER_ID, { fields: "followers_count,follows_count,media_count" }, token)),
    Promise.all(TOTALS.map(total)), Promise.all(Object.entries(BREAKDOWNS).map(split)),
    daily("follower_count", "abonnes_gagnes"), daily("reach", "portee")]);
  const jours = {};
  for (const [day, column, value] of [...(gained || []), ...(reach || [])]) (jours[day] ||= {})[column] = value;
  return { abonnes: profile?.followers_count, abonnements: profile?.follows_count, publications: profile?.media_count,
    totaux: Object.fromEntries(totals.filter(Boolean)), repartitions: Object.fromEntries(splits.filter(Boolean)), jours };
}

async function collect(env) {
  const IG_USER_ID = accountId(env); // before any reading: a missing setting writes nothing
  const moment = localMinute(new Date(), env.TASTECUT_TZ);
  const key = `releves/${moment.slice(0, 10)}.json`;
  try {
    const { data } = await graph(`${IG_USER_ID}/media`, { fields: "id,media_product_type,timestamp,permalink,caption", limit: "50" }, env.IG_TOKEN);
    const limit = Date.now() - RECENT_DAYS * 86400000;
    const reels = data.filter((m) => m.media_product_type === "REELS" && Date.parse(m.timestamp) >= limit).slice(0, MAX_REELS);
    const [rows, compte] = await Promise.all([Promise.all(reels.map((reel) => row(reel, moment, env.IG_TOKEN))), account(env.IG_TOKEN, IG_USER_ID)]);
    await env.RELEVES.put(key, JSON.stringify({ moment, rows, compte }));
    return { moment, reels: rows.length, erreurs: rows.filter((r) => r.erreur).length, abonnes: compte.abonnes, totaux: Object.keys(compte.totaux).length, repartitions: Object.keys(compte.repartitions).length, jours: Object.keys(compte.jours).length };
  } catch (error) {
    await env.RELEVES.put(key, JSON.stringify({ moment, rows: [], erreur: String(error.message) }));
    return { moment, reels: 0, erreur: String(error.message) };
  }
}

async function snapshots(env) {
  const listing = await env.RELEVES.list({ prefix: "releves/" });
  const out = [];
  for (const object of listing.objects) out.push(await (await env.RELEVES.get(object.key)).json());
  return out;
}

export default {
  async scheduled(_event, env, ctx) { ctx.waitUntil(collect(env)); },
  async fetch(request, env) {
    if (!env.READ_KEY || request.headers.get("Authorization") !== `Bearer ${env.READ_KEY}`) return new Response("non", { status: 401 });
    const { pathname } = new URL(request.url);
    let body;
    try {
      body = pathname === "/run" ? await collect(env) : pathname === "/releves" ? await snapshots(env) : null;
    } catch (error) {
      return new Response(error.message, { status: 500 });
    }
    return body ? Response.json(body) : new Response("inconnu", { status: 404 });
  },
};
