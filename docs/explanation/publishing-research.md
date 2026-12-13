# The research behind publishing and measuring

The publishing tools were not designed from intuition. Each choice comes from a research note written while building them (October to December 2026): Meta's own documentation first, then measured studies, then practitioners. This page keeps the conclusions and their sources, without the creator's own statistics.

Evidence levels:
- **Established**: Meta's documentation or a public statement by Instagram, a licence text, or a published measurement with its method.
- **Practice**: practitioners and tools converge, without a controlled measurement.
- **Hypothesis**: a deduction, to test on your own account.

Platforms change without notice. Read the date of each source, and check Meta's documentation again before relying on a limit.

How to set it all up: [docs/how-to/publish-to-instagram.md](../how-to/publish-to-instagram.md).

## Publishing through the official API

- **Established.** Every way of publishing automatically that the research found (paid schedulers, MCP servers, scripts) goes through the same door: Meta's Instagram Graph API. A Reel is published in two steps: create a container (video, caption, cover), then publish it. A container that is never published expires after 24 hours and stays invisible. tastecut uses these two steps as a safety: `prepare` makes the container, and only `publish --code` makes it public.
- **Established.** An app in development mode publishes to its admins' own accounts without Meta's app review, so a home-made script is free for your own account. The paid services (from about 6 to 150 dollars a month) mostly carry the Meta app for you.
- **Established.** The API cannot add music from Instagram's library. A video that needs a library track is posted by hand.
- **Established.** Meta exposes a music rights check on the container before publication (`copyright_check_status`). `ig_publish.py status` shows it.

Sources: [Meta, content publishing](https://developers.facebook.com/docs/instagram-platform/content-publishing/), [Meta, IG User Media reference](https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/media), [Meta, copyright detection](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/copyright-detection).

## Trial Reels, and why the video goes through a signed link

- **Established.** Trial Reels are shown to non-followers first; you choose later whether to share them with your followers. Instagram presents them as a way to test content without exposing your audience to every attempt.
- **Established (two tests on a real account).** The trial parameter (`trial_params`) is documented for videos sent by URL, not for the local "resumable" upload. A local upload with that parameter went out as a normal post, with no error from Meta. The same request sent by URL, first through a temporary tunnel, then through a signed Cloudflare R2 link, was published as a trial both times. Hence the design: a private bucket, a link valid one hour, the file deleted right after, and `publish` refusing any trial prepared by local upload.
- **Established.** No API field says "this is a trial". `is_shared_to_feed` is only a hint, so the tools warn when it looks wrong and ask you to check the app.
- **Practice.** Third parties report about 20 trial Reels a day per account, error code 9 with subcode 2207078 at the limit, and subcode 2207081 for accounts that do not accept trials.
- **Practice.** Some creators repost their best trial as a new post on the main feed instead of sharing it, so that it reaches a new audience. That claim has not been measured. Instagram also asks creators not to upload the same file twice and replaces identical copies with the original, so a repost must be a real variant.

Sources: [Instagram, trial Reels](https://creators.instagram.com/blog/instagram-trial-reels), [Meta, resumable uploads](https://developers.facebook.com/documentation/instagram-platform/content-publishing/resumable-uploads), [Instagram, recommendations and originality](https://creators.instagram.com/recommendations-and-originality).

## Scheduling while the Mac is off

- **Established.** The API has no publication date parameter, and a container expires after 24 hours. Scheduling therefore cannot be "prepare now, publish later". The Worker does everything on the day: it sends the video at the planned time, waits for Meta's processing over several wake-ups, then publishes.
- **Design choices.** The Worker checks that the stored file is still the one you validated (its checksum), writes its state before publishing so that a Reel can never go out twice, never publishes more than six hours late (it would be at an hour you did not choose), and alerts you on every result.

## What the Reels recommendation rewards

- **Established.** Meta ranks each Reel with per-viewer predictions: the probability of watching less than 3 seconds, of watching longer than 95% of people on Reels of the same length, of commenting, resharing, sharing outside Instagram, following the author, tapping "Interested", using the sound. The weights are not published.
- **Established.** To reach non-followers, shares in messages weigh "a bit more"; for followers, likes weigh "a bit more". Watch time counts in both cases. No coefficient exists: "one share is worth five likes" is invented.
- **Established.** Since 2024, every eligible Reel is first shown to a small audience, then to wider circles if it performs, followers or not. The first test happens among strangers.
- **Established.** Eligibility comes before quality: original content, no watermark, three minutes at most, within the recommendation guidelines. An account that keeps breaking them can become non-recommendable as a whole, which is visible in Account Status. That is the real mechanism behind what people call a "shadowban".
- **Established.** Watch time is judged against Reels of the same length, so a short Reel is not favoured in itself. On 9.8 million brand Reels (Socialinsider, January to June 2026), median views peak between 45 and 60 seconds and collapse beyond three minutes.
- **Practice.** The posting hour has a weak, unstable effect: studies contradict each other. Frequency has a measured but modest one: going from 1–2 to 3–5 posts a week gives about 12% more reach per post (Buffer, 2.1 million posts).
- **Established.** Hashtags do not bring reach (five at most since December 2025), "link in bio" does not lower it, and Instagram search matches posts by their text (name, bio, caption).

What tastecut draws from it: each Reel is judged on the indicator of its funnel stage rather than on raw views (`etages.py`), eligibility is protected by the lint (length, safe zones, music you chose), and A/B tests never republish the same file.

Sources: [Meta Transparency Center, Instagram Reels chaining](https://transparency.meta.com/features/explaining-ranking/ig-reels-chaining/), [Instagram ranking explained](https://about.instagram.com/blog/announcements/instagram-ranking-explained/), [Instagram, recommendations eligibility](https://creators.instagram.com/blog/instagram-recommendations-eligibility-tips-creators), [Socialinsider, Reels length](https://socialinsider.io/blog/instagram-reels-length/), [Buffer, how often to post](https://buffer.com/library/how-often-to-post-on-instagram/).

## Openings

- **Established.** Instagram measures the first three seconds explicitly (skip rate, in creators' insights since 2025), then watch time, likes per reach and shares per reach.
- **Established (one study, brand Reels on Facebook).** A human voice in the first three seconds improves retention (+11.7% at 3 s, +24.7% at 10 s); a fast pace does not help; loops clearly increase the reach of videos of seven seconds or less. Opening on a face helps at three seconds but loses at thirty.
- **Practice.** Hook text on screen helps mostly videos without speech.
- **Practice.** Among artists and craftspeople who grew an audience, the recurring openings are the gesture already in progress, the result shown for a second before the process, a promised transformation, a concrete stake, and the story in episodes.
- **Established.** Follower count remains the first predictor of virality. A good opening gets past the three-second barrier; it does not turn a niche account into a mass one by itself.

What tastecut draws from it: the lint checks the opening (first frame, first visible change, leading silence), and opening pairs (`ab_paire.py`) test two openings that differ by nothing else.

Sources: [Emplifi, Facebook Reels data](https://emplifi.io/resources/facebook-reels-data/), [Social Media Today, retention insights](https://www.socialmediatoday.com/news/instagram-adds-retention-insights-reels/758464/), [Social Media Today, share rates and reach](https://www.socialmediatoday.com/news/instagram-chief-post-share-rates-key-driver-reach/716540/).

## A/B tests with few views

- **Established.** The unit of observation is the Reel, not the viewer. All the views of a Reel depend on one distribution decision by the recommendation system, so a Reel with 1,000 views is one observation, not 1,000. Engagement counts are overdispersed and heavy-tailed; a Poisson test on two Reels' views declares 10% gaps "significant" and is wrong.
- **Established (calculation).** Between comparable Reels of a small account, views typically vary by a factor of about three for no visible reason. A single A/B is readable only if one version beats the other by roughly ×2.7 to ×7. A +30% gap on one pair says nothing.
- **Established.** Rates (shares, saves, follows per 1,000 views) are more stable than volumes, and need a few thousand views per variant to separate realistic gaps.
- **Practice.** Read at 24 hours, 72 hours and 7 days, and conclude only at 7 days.

The protocol in `ab_registry.py` follows from this: compare each Reel to the median of the last ten trial Reels in log, read action rates per 1,000 views, count a test only when its gap leaves the noise band (×1.5 for views, ±20% for rates), call a variable a lead at 3 of 3, a rule at 5 of 5 or 7 of 8 with a sign test, and drop it after eight tests without a verdict.

Sources: [Evan Miller, how not to run an A/B test](https://www.evanmiller.org/how-not-to-run-an-ab-test.html), [engagement on Facebook and Instagram, arXiv 2010.14950](https://arxiv.org/pdf/2010.14950), [heavy-tailed activity, arXiv 1703.05545](https://arxiv.org/pdf/1703.05545), [statsmodels, two-sample Poisson test](https://www.statsmodels.org/dev/generated/statsmodels.stats.rates.test_poisson_2indep.html).

## Music rights

Not legal advice: these are published terms and observed practice, which change without notice. Keep a dated copy of each licence you rely on.

- **Established.** Music from Instagram's library is licensed for personal use. Commercial or non-personal use needs a licence of your own, and content can be blocked, muted or removed.
- **Established.** Creative Commons music synchronised with images always produces adapted material: ND forbids it, and SA requires the video itself to be under BY-SA. Outside Instagram's library, keep CC0, public domain and CC BY tracks only.
- **Established.** Meta's Sound Collection can be used for commercial or non-commercial purposes, inside Meta's products only.
- **Practice.** "Royalty-free" does not mean "never claimed": libraries register their tracks in fingerprinting systems, and a licence protects you in law, not from automatic detection.

What tastecut draws from it: the lint blocks music you did not choose, room sound is the default, and a video with a library track is posted by hand.

Sources: [Instagram, copyright](https://help.instagram.com/126382350847838), [Creative Commons, BY 4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en), [Creative Commons, ShareAlike interpretation](https://wiki.creativecommons.org/wiki/ShareAlike_interpretation), [Meta Sound Collection](https://business.facebook.com/sound/collection/).

## Safe zones

- **Established.** Instagram publishes no safe zone for organic Reels. The only official figures are those for Reels ads, and the "organic" figures found online come from third parties who do not give their method and contradict each other (from 220 to 672 pixels at the bottom).
- **What tastecut does instead.** `tools/safe_zones.py` draws the zones measured on real phone screenshots over control frames, and the lint keeps captions and legends out of them. Measure your own phone once and adjust the values if your audience sees something else.

Source: [Meta, Reels ads guide](https://www.facebook.com/business/ads-guide/update/video/instagram-reels).
