# QuizArena Question Bank Expansion & Selection Report

This report summarizes the expansion of QuizArena's server-authoritative trivia pool from **120** to **2,400** unique questions (**400 per category** across all six categories), the additive SQLite schema upgrade (`SCHEMA_VERSION = 2`), anti-repetition question selection, validation methodology, and live verification metrics.

---

## 1. Inventory & Difficulty Distribution

Questions are organized into six validated JSON files under `backend/data/` (bundled into Cloudflare Workers via `wrangler.jsonc` and never exposed as static assets):

| Category (`topic_id`) | File | Total | Easy | Medium | Hard | Subtopics |
|---|---|---:|---:|---:|---:|---:|
| Computer Science (`computer-science`) | `backend/data/computer-science.json` | 400 | 139 (34.8%) | 181 (45.2%) | 80 (20.0%) | 20 |
| World History (`world-history`) | `backend/data/world-history.json` | 400 | 139 (34.8%) | 181 (45.2%) | 80 (20.0%) | 24 |
| Geography (`geography`) | `backend/data/geography.json` | 400 | 139 (34.8%) | 181 (45.2%) | 80 (20.0%) | 21 |
| India (`india`) | `backend/data/india.json` | 400 | 139 (34.8%) | 181 (45.2%) | 80 (20.0%) | 11 |
| Japan (`japan`) | `backend/data/japan.json` | 400 | 139 (34.8%) | 181 (45.2%) | 80 (20.0%) | 14 |
| Russia (`russia`) | `backend/data/russia.json` | 400 | 139 (34.8%) | 181 (45.2%) | 80 (20.0%) | 11 |
| **Total** | **6 category files** | **2,400** | **834 (34.8%)** | **1,086 (45.2%)** | **480 (20.0%)** | **101** |

- All 120 original question IDs (`cs-01`..`cs-20`, `wh-01`..`wh-20`, `geo-01`..`geo-20`, `in-01`..`in-20`, `jp-01`..`jp-20`, `ru-01`..`ru-20`) were preserved verbatim alongside their meanings so historical matches remain valid.
- Every question includes `id`, `topic_id`, `difficulty` (`Easy`/`Medium`/`Hard`), `subtopic`, 4 distinct `options`, `correct_index`, `explanation`, and non-placeholder `source` (`label` + `reference`).

---

## 2. Duplicate & Near-Duplicate Resolution

Automated validation via [`scripts/validate_question_bank.py`](../scripts/validate_question_bank.py) inspects every entry across all six topics simultaneously using normalized prompt checks, stopword-filtered Jaccard token similarity (`>= 0.62`), `difflib.SequenceMatcher` (`>= 0.82` with `>= 0.55` token overlap), and same-answer collision buckets (`same_answer` + Jaccard `>= 0.35`).

A total of **16 items** were flagged and repaired/replaced across the build:

- **Computer Science (2 phrasing fixes):** Reworded `cs-041` (AND gate vs `cs-07` XOR) and `cs-235` (Heapsort vs `cs-01` binary search) to eliminate stem repetition.
- **World History (1 duplicate replaced):** Replaced `wh-327` (duplicated `wh-291` New Zealand 1893 women's suffrage) with Charles Lindbergh's May 1927 transatlantic flight.
- **Geography (4 duplicates replaced):** Replaced `geo-039` (overlapped `geo-20` Greenwich Prime Meridian) with Nullarbor Plain; replaced `geo-238` (duplicated `geo-032` Iberian Peninsula) with Yucatan Peninsula; replaced `geo-247` (duplicated `geo-031` Scandinavian Peninsula) with Faroe Islands; and replaced `geo-381` (duplicated `geo-133` Challenger Deep) with Marie Tharp's ocean-floor mapping.
- **India (2 duplicates replaced):** Replaced `in-266` (duplicated `in-102` Ustad Ahmad Lahori / Taj Mahal) with the Modhera Sun Temple; replaced `in-378` (duplicated `in-030` Kautilya's *Arthashastra*) with Kalhana's *Rajatarangini*.
- **Japan (6 overlaps/duplicates replaced):** Replaced `jp-030` (duplicated `jp-180` Horyu-ji; resolved cleanly to Asuka-dera), `jp-041` (duplicated `jp-196` Byodo-in -> Taiho Code 701 CE), `jp-055` (duplicated `jp-166` Ginkaku-ji -> Kotoku-in Kamakura Great Buddha), `jp-189` (overlapped `jp-026` Todai-ji -> Dogo Onsen Honkan 1894), `jp-237` (duplicated `jp-029` Sei Shonagon -> Kenji Miyazawa), and `jp-272` (duplicated `jp-10` Kintsugi -> Kano school).
- **Russia (1 cross-category duplicate replaced):** Replaced `ru-124` (duplicated `wh-364` Warsaw Pact 1955) with Novosibirsk's Akademgorodok scientific center (1957).

After these fixes, `scripts/validate_question_bank.py --strict` passes across all **2,400** questions with **0 errors** and **0 near-duplicates**.

---

## 3. Factual Verification Coverage (Honest Disclosure)

- **Web-verified representative sample (30 questions total — 5 per category):** Checked directly via live web search against primary standards and authoritative references (`ISO/IEC 9899`, `IETF RFC 5905`, `IEEE POSIX`, Python 3 Docs, Encyclopaedia Britannica, UNESCO World Heritage Centre, NASA History Division, NOAA, USGS, Archaeological Survey of India, ISRO, Nobel Prize Archives):
  - **Computer Science:** `cs-096` (C11 6.3.2.3 pointer alignment UB), `cs-131` (Python `__enter__`/`__exit__`), `cs-326` (RFC 5905 NTP UDP port 123), `cs-381` (Shannon 1948 paper), `cs-399` (POSIX `2>&1`).
  - **World History:** `wh-036` (Behistun Inscription), `wh-246` (1787 London Abolition Committee), `wh-286` (Newcomen 1712 engine), `wh-376` (Explorer 1, 1958), `wh-396` (1968 NPT).
  - **Geography:** `geo-083` (Torres Strait), `geo-129` (Drakensberg *uKhahlamba*), `geo-303` (Rossby waves), `geo-369` (magnetic declination), `geo-393` (Humboldt 1817 isotherms).
  - **India:** `in-086` (Uttaramerur Chola inscriptions), `in-266` (Modhera Sun Temple, Chaulukya Bhima I, 1026–27 CE), `in-276` (Victoria Memorial, William Emerson), `in-316` (Aryabhata 1975 Kosmos-3M / Kapustin Yar), `in-398` (*Silappatikaram*, Ilango Adigal).
  - **Japan:** `jp-036` (*Man'yoshu*, ~759 CE, 20 vols), `jp-079` (Francis Xavier, Kagoshima 1549), `jp-349` (*Aspergillus oryzae* national fungus designation), `jp-379` (Shuji Nakamura, Nichia blue LED), `jp-397` (Hideki Yukawa 1935 pion prediction).
  - **Russia:** `ru-036` (Michael Romanov 1613 Zemsky Sobor), `ru-129` (GOELRO 1920 electrification plan), `ru-173` (Soviet N1 Moon rocket four failed test launches), `ru-266` (Moscow Kremlin Dormition Cathedral by Aristotele Fioravanti, 1475–1479), `ru-397` (Vasily Kandinsky *Concerning the Spiritual in Art*, 1911 Munich).
  - All 30 sampled facts matched the cited references with zero factual errors.
- **Limitation:** The remaining **2,370** questions were checked through structural/schema/source rules, near-duplicate analysis, and category-review passes rather than individually queried via web search one by one.

---

## 4. Anti-Repetition & Variety Selection Algorithm

1. **Additive History Persistence (`SCHEMA_VERSION = 2`):**
   - [`backend/schema.sql`](../backend/schema.sql) adds table `player_question_history(player_id, topic_id, question_id, times_seen, last_seen_ms)` with primary key `(player_id, topic_id, question_id)` and covering index `idx_pqh_player_topic_recent(player_id, topic_id, last_seen_ms DESC)`.
   - Bounded by `QUESTION_HISTORY_WINDOW = 450` rows per `(player_id, topic_id)` inside [`backend/game.py`](../backend/game.py): `_load_player_question_histories` reads at most 450 recent records per player and `_record_player_question_history` upserts match question encounters while pruning older entries beyond the window cap.
2. **Tiered Freshness + Balanced Variety Selection ([`backend/questions.py`](../backend/questions.py)):**
   - Partition the 400-question category pool into freshness tiers across all match participants:
     1. **Unseen by all participants** (shuffled randomly).
     2. **Seen by some (not all) participants** (for 2-player matches, grouped oldest-first by `(total_seen, last_seen_ms // 1000)` and shuffled inside equal-age ties).
     3. **Seen by all participants** (ordered oldest-first by `(total_seen, last_seen_ms // 1000)` so oldest encounters always recycle before recent ones).
   - Pick a balanced 7-question difficulty mix per match (50/50 choice between `3 Easy / 3 Medium / 1 Hard` and `2 Easy / 3 Medium / 2 Hard`) and select candidates preferring unused subtopics and matching difficulty while strictly honoring the freshness tiers and never repeating a question ID inside a match.
   - Shuffle final question order and each question's `options_order` `[0..3]` once on the server so both participants in multiplayer duels receive the exact same question sequence and option ordering without exposing answer keys.

---

## 5. Performance, Testing & Live Deployment Verification

- **Question bank startup load time (`QuestionBank.load_from_file()`):** `20.86 ms` locally for all 2,400 questions.
- **Anti-repetition & test results (`pytest -v` -> `30 passed in 1.81s`):**
  - **50 consecutive solo matches (`350` questions from `400` in Computer Science):** `350 / 350` unique (**0 repeats**, [`tests/test_question_selection.py`](../tests/test_question_selection.py)).
  - **21-question exhaustion fixture:** Matches 1–3 (`21` questions) had `0` repeats; Match 4 recycled only Match 1's oldest questions (`0` from Matches 2 or 3).
  - **Two-player duel test:** Players with disjoint solo histories (`~210` seen total) played 10 consecutive duels (`70` shared questions) with `0` repeats and identical `question_id` / `options_order`.
  - **DO additive v1 -> v2 migration ([`tests/test_do_sqlite_and_lifecycle.py`](../tests/test_do_sqlite_and_lifecycle.py)):** Verified legacy v1 tables, `category_stats`, and active matches survive `ensure_schema` untouched while creating `player_question_history`.
- **Cloudflare Workers Deployment & Live Checks:**
  - **Bundle upload (`pywrangler deploy`):** `3977.48 KiB` raw / **`969.20 KiB` gzipped** (`243` modules, well under Cloudflare's `3 MiB` gzipped Free-tier limit), `Worker Startup Time: 1365 ms`.
  - **Public two-domain Playwright verification (`tests/verify_deployed.py` -> `9/9 PASS`):** Confirmed `question_count: 2400` on both `https://quiz.ujjwalraj.online` and `https://quiz.feminismindia.com`, zero private JSON leaks, zero overlapping prompts between Match 1 and Mutual Rematch Match 2 in Computer Science, intact pre-existing rankings (`Ujjwal Raj`, `Utkarsh`), and active-match survival across live mid-match redeployment (**Version `ed6a0494-2987-49f2-982e-1dc9d8c778af`**).
