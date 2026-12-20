# Phase 0 research notes

Checked **2026-12-20**. Four research passes (parts A–D below) used live web sources: PyPI, official docs, release pages, CBIC/PIB coverage, Render pricing pages, GOV.UK, UX4G, and the Zoho and Vyapar help centres. Part E is hands-on checks done on Rudra's machine. Anything not confirmed from a primary source is marked **UNVERIFIED** in place. This is research, not legal or tax advice: GST and DPDP points must be confirmed with a CA and a lawyer.

## Summary: what matters, and where the brief and reality disagree

| # | Finding | Effect on the brief |
|---|---|---|
| 1 | **Python 3.13 is security-fixes-only** (since Oct 2026); the last Windows installer was 3.13.17. Python 3.14.11 is current, and every native dependency ships 3.14 wheels. | **Brief says 3.13. Proposal: 3.14** (D-002). Needs Rudra's OK. |
| 2 | **Django 6.1.4** is current; 6.2 LTS is due April 2027. Django moves to year-based numbering after 6.2 (the next release is “2028”, not 7.0). Built-in CSP (`ContentSecurityPolicyMiddleware`, `SECURE_CSP`, `{{ csp_nonce }}`, plus 6.1's `{% csp_nonce_attr %}`) and `{% partialdef %}` template partials cover what we need without django-csp or django-template-partials. | Matches the brief. |
| 3 | **htmx 4.0.2 is released**, but npm's default is still **2.0.11**. Under a strict CSP, htmx 2 needs `allowEval=false`, `allowScriptTags=false`, `includeIndicatorStyles=false`; send CSRF with `hx-headers` on `<body>`. | Matches the brief (stay on 2.x, revisit in 2027). |
| 4 | **Auth:** allauth supports phone + password login without SMS (`ACCOUNT_PHONE_VERIFICATION_ENABLED=False`), but has no invite flow and can't require 2FA for only some users. About half our requirements are custom either way. | **Proposal: built-in auth + django-axes + django-otp** (D-008). |
| 5 | **Tenancy:** a shared schema with a `business` FK, plus **django-scopes** (raises on any query without an active business) as a safety net. RLS isn't cheap enough for v1, but prepare for it (separate DB roles for migrations and the app). | Matches the brief; adds django-scopes (D-006, D-007). |
| 6 | **Indian number grouping:** Django can do lakh grouping (`NUMBER_GROUPING=(3,2,0)`), but there is **no `gu` or `en_IN` locale** in Django, and `USE_THOUSAND_SEPARATOR` puts commas into years and IDs. | **Write our own tested `inr` filter** (D-012). Gujarati needs a custom `LANG_INFO` entry. |
| 7 | **Amount in words:** num2words has `en_IN` (lakh/crore), but no released Hindi and no Gujarati. | Write our own; Gujarati/Hindi numbers 1–99 need native-checked tables (D-013). |
| 8 | **pg_trgm and Indic scripts:** trigram word-splitting breaks Gujarati/Devanagari words at the virama, nukta and (under ICU) matras. | Normalised `search_text` column, `icontains` plus similarity ranking, ICU collations for sorting only. Verify with `show_trgm` on the real server (D-014). |
| 9 | **Fonts:** **Mukta Vaani breaks Gujarati conjuncts** (શ્રી → શ્‌રી) in WeasyPrint on Windows and Linux and in Chromium; the fault is the font file. Anek Gujarati and Anek Devanagari (Ek Type, the same foundry) shape correctly and have ₹ and `tnum`. Mukta's default digits are proportional, and `tnum` covers only Western 0–9. | **Decided 2026-12-20: the Anek family (Latin + Devanagari + Gujarati) replaces Mukta / Mukta Vaani** (D-022; brief updated). Use `tabular-nums` everywhere; keep Western digits. |
| 10 | **GST 2.0** (22 Sep 2025): the main slabs are 0/5/18/40%, plus special 0.25/1.5/3%. 12% and 28% are gone for general goods; compensation cess is nil from 1 Feb 2026. CGST+SGST vs IGST depends on the supplier's state vs the place of supply (the delivery location). There are 5 UTs with UTGST. Section 170 rounding is per invoice. | Matches the brief. Seed list in part C. The CBIC PDFs couldn't be opened, so a CA must confirm. |
| 11 | **Render:** no India region; **Singapore** is nearest (~60–90 ms from Gujarat, estimated). Recommended setup ≈ **$42/month (≈ ₹3,850)** including a small staging environment. PITR is 3 days on the free Hobby workspace and 7 days on Pro ($25/month). | Matches the brief. Cost table in part C. Alternatives (DigitalOcean Bangalore, Lightsail Mumbai) are cheaper and closer, but Rudra would run the server himself. |
| 12 | **DPDP Rules** notified Nov 2025; most obligations apply from **about May 2027**, which may fall during the pilot. Breach: notify without delay, detailed report within 72 h; keep logs ≥ 1 year. | Matches the brief; build privacy features before May 2027. |
| 13 | **SMS OTP** needs DLT registration (~₹5,900 + GST and company documents) plus ~₹0.13–0.25 per SMS. | Deferring it is right. |
| 14 | **Several packages lag on Django 6.1 declarations**: whitenoise (support unreleased), django-storages (no release since Apr 2025), openpyxl (Jun 2024), factory_boy, pytest-django, django-environ, django-scopes. All are pure Python. | Smoke-test them in Phase 1 before relying on them (D-004). |
| 14b | **WeasyPrint 70.0 on Linux (production setup):** Hindi, Latin, ₹, lakh grouping, tabular numbers and page counters are all correct; Gujarati is correct with any working Gujarati font. WeasyPrint ignores `font-weight` ranges, so variable fonts need static instances for PDFs. | PDF requirement is achievable; see Part E. |
| 15 | **Docker:** WSL2 is now installed and Docker Desktop runs (29.10.2). | Resolved 2026-12-20. |
| 16 | **WeasyPrint 70.0** is current (a security release). Debian's apt package is old (62.3), so pip-install it on top of Debian's Pango (≥ 1.44; Debian 13 has 1.56). | The Dockerfile in Phase 1 does this. |

## Part E: hands-on checks (Claude, 2026-12-20)

- **Fonts** (fontTools, 2026-12-20):
  - Mukta: Devanagari + Latin + ₹; it has `tnum`. Default digit advance widths range from 364 to 575 units (proportional), so tables must set `font-variant-numeric: tabular-nums`.
  - Mukta Vaani: Gujarati + Latin + ₹; it has `tnum` and `gjr2`/`gujr` GSUB scripts, but **its Gujarati conjuncts are broken** (next bullet).
  - Candidates (from `github.com/google/fonts`, all SIL OFL 1.1, in `docs/research/weasyprint-test/candidate-fonts/`):

    | Font | Foundry | Scripts | ₹ | `tnum` | Format |
    |---|---|---|---|---|---|
    | Anek Gujarati | Ek Type | Gujarati + Latin | yes | **yes** | variable (wght 100–800, wdth 75–125) |
    | Anek Devanagari | Ek Type | Devanagari + Latin | yes | **yes** | variable (same axes) |
    | Noto Sans Gujarati | Google | Gujarati + Latin | yes | no | variable |
    | Hind Vadodara | Indian Type Foundry | Gujarati + Latin | yes | no | static |
- **Gujarati conjunct test** (`docs/research/weasyprint-test/`):
  - Tested in three renderers:
    - the WeasyPrint 70.0 official Windows build
    - WeasyPrint 70.0 **on Linux** (Docker `python:3.14-slim-trixie`, Pango 1.56.3, HarfBuzz 10.2.0), which is the production setup
    - Chromium
  - Files:
    - `po-test.html` → `po-test.pdf` (Windows) and `po-test-linux.pdf` (Linux)
    - `font-compare.html` → `font-compare-linux.pdf`

  | Font | Windows WeasyPrint | Linux WeasyPrint | Chromium |
  |---|---|---|---|
  | **Mukta Vaani** (brief's choice) | ❌ broken | ❌ broken | ❌ broken |
  | Anek Gujarati | — | ✅ | ✅ |
  | Noto Sans Gujarati | — | ✅ | ✅ |
  | Hind Vadodara | — | ✅ | ✅ |
  | Mukta (Hindi) | ✅ | ✅ | ✅ |
  | Anek Devanagari (Hindi) | — | ✅ | ✅ |

  - "Broken" means શ્રી renders as શ્‌રી with a visible halant, and ક્ષ, જ્ઞ, દ્ર, ત્ર, પ્ર and સ્ટોક break the same way. Simple letters and matras are fine.
  - Every renderer breaks it the same way, so **the fault is in the Mukta Vaani font file itself** (Google Fonts build, version 2.538). It is not WeasyPrint.
  - **Correction:** an earlier note said this font shaped correctly in Chromium. That was wrong. I missed the broken conjuncts at mockup scale and caught them with a zoomed comparison.
- **Phase 1 re-run with the app's own files (2026-12-20):** `po-test-anek-families.html` → `po-test-anek-families-linux.pdf`, rendered in the dev image (WeasyPrint 70.0, Linux) from `static/fonts/*.woff2`.
  - First attempt, with the browser CSS (one `"Anek"` family split by `unicode-range`): Gujarati was right, but Latin and Hindi printed wrong glyphs, with digits shifted by one glyph (0713 printed as 1824). WeasyPrint embedded one file for the three faces of the same family and weight.
  - With one family name per script, glyphs were right, but every space inside Gujarati or Hindi text printed as a box (WeasyPrint log: `.notdef glyph rendered ... " " (U+0020)`). WeasyPrint shapes the whole run, spaces included, with the script's own file, and the subset held only that script.
  - Both fixed: separate family names in PDF CSS, and space, digits, punctuation and ₹ added to the Indic files (not to their CSS `unicode-range`). The PDF is correct: conjuncts, ₹, Indian grouping, `tnum`. Details in D-022; a test guards it.
  - Note: copying Hindi conjunct text out of the PDF gives garbled characters (the PDF's text layer), as in Phase 0. The printed page is correct. Worth checking whether this matters to pilots (search in PDF readers).
  - The mockups now use Anek Gujarati for Gujarati (restricted with `unicode-range` to U+0A80–0AFF), so the design directions show correct text.
- **Everything else in the PDF is correct** on Linux, as it was on Windows:
  - Hindi (श्री गणेश ट्रेडर्स, क्ष, त्र, श्र, ज्ञ, द्ध, क्ष्म, सरसों)
  - Latin, ₹, Indian grouping, tabular amounts, right-aligned columns, and the "Page 1 of 1" counter
- **WeasyPrint limitation:** it ignores `font-weight: 100 900` ranges in `@font-face` ("invalid value"). Variable fonts therefore need **static weight instances** for PDFs (fontTools `varLib.instancer`), or one `@font-face` per weight. Browsers handle the range fine.
- **Docker:** works since Rudra installed WSL2 (Docker 29.10.2, linux/amd64, 2026-12-20).
- **Mockups in the browser:** fonts don't load over `file://`, so serve the folder over HTTP.

---

## Part A. Dependency versions and compatibility (Phase 0 research)

Checked 2026-12-20. All version numbers and dates below were looked up live today. PyPI data came from the `https://pypi.org/pypi/<pkg>/json` API; npm data came from `https://registry.npmjs.org/<pkg>`. Official docs and release pages are cited per item. "Py 3.13/3.14" means the package declares support in its PyPI classifiers, or ships cp313/cp314 wheels. "Classifier lag" means the package doesn't declare support yet. That lag is common for pure-Python packages and doesn't by itself mean they are broken. "UNVERIFIED" means I could not confirm the point from an official source.

### 1. Summary table

| Item | Latest stable | Released | Py 3.13 | Py 3.14 | Django 6.1 | Source | Checked |
|---|---|---|---|---|---|---|---|
| **Python 3.14** | 3.14.11 | 2026-12-08 | n/a | bugfix stage; EOL 2030-10 | supported | python.org/downloads, devguide.python.org/versions | 2026-12-20 |
| **Python 3.13** | 3.13.18 (source-only) | 2026-10-25 | **security-only stage since Oct 2026**; EOL 2029-10 | n/a | supported | python.org/downloads/release/python-31318 | 2026-12-20 |
| Python 3.15 (FYI) | 3.15.3 | 2026-12-08 (3.15.0 on 2026-10-09) | n/a | n/a | supported from 6.1.3 | python.org | 2026-12-20 |
| **Django** | **6.1.4** (6.1.0 released 2026-08-05) | 2026-12-02 | yes | yes (3.12-3.15) | — | djangoproject.com/download, pypi Django | 2026-12-20 |
| Django 6.2 LTS | planned **April 2027** | — | — | — | — | djangoproject.com/download | 2026-12-20 |
| Django 5.2 LTS | 5.2.20 | 2026-12-02 | yes | yes | — | extended support ends **April 2028** | 2026-12-20 |
| psycopg (3) | 3.3.10 | 2026-12-08 | yes | yes (cp314 wheels in -binary) | yes (needs psycopg 3.1.12+) | pypi psycopg, psycopg.org install docs | 2026-12-20 |
| psycopg-binary / psycopg-c | 3.3.10 / 3.3.10 | 2026-12-08 | yes | yes | yes | pypi | 2026-12-20 |
| psycopg-pool | 3.3.4 | 2026-12-08 | yes | yes | yes (`OPTIONS["pool"]`) | pypi, Django databases docs | 2026-12-20 |
| PostgreSQL | **19.0** (19 released 2026-11-19); 18.7 | 2026-11-19 / 2026-11-12 | — | — | Django 6.1 supports **PG 15+** | postgresql.org, Django 6.1 release notes | 2026-12-20 |
| WeasyPrint | 70.0 (security release) | 2026-09-08 | yes | yes | n/a | pypi, doc.courtbouillon.org | 2026-12-20 |
| htmx 2.x | **2.0.11** (npm `latest`) | 2026-09-22 (npm publish) | — | — | n/a | registry.npmjs.org/htmx.org, htmx.org | 2026-12-20 |
| htmx 4.x | **4.0.2** (npm `next`; 4.0.0 released 2026-08-28) | 2026-11-18 | — | — | n/a | github.com/bigskysoftware/htmx/releases, four.htmx.org | 2026-12-20 |
| django-allauth | 65.23.2 | 2026-12-17 | yes | yes (3.11-3.15) | yes (classifiers 4.2-6.1) | pypi, docs.allauth.org | 2026-12-20 |
| django-otp | 1.8.1 | 2026-12-10 | UNVERIFIED (no classifiers) | UNVERIFIED | requires Django>=5.2; 6.1 UNVERIFIED | pypi, django-otp-official.readthedocs.io | 2026-12-20 |
| django-storages | 1.14.6 (**no release since 2025-04-02**) | 2025-04-02 | classifier lag (3.12) | classifier lag | classifier lag (5.1). GitHub master (2026-08-02) declares 4.2/5.2/6.0 and Py 3.10-3.14, but that change is unreleased. 6.1 UNVERIFIED | pypi, github jschneier/django-storages | 2026-12-20 |
| boto3 | 1.45.5 | 2026-12-18 | yes | yes | n/a | pypi | 2026-12-20 |
| whitenoise | 6.12.0 | 2026-02-27 | yes | yes | release declares up to 6.0. "Add Django 6.1 support" is in the changelog's **Unreleased** section | pypi, whitenoise changelog | 2026-12-20 |
| argon2-cffi | 25.1.0 (bindings 26.2.0, abi3 wheels) | 2025-06-03 | yes | yes | n/a (`Argon2PasswordHasher`) | pypi | 2026-12-20 |
| phonenumbers | 9.0.45 | 2026-12-04 | classifier lag (pure Python) | classifier lag | n/a | pypi | 2026-12-20 |
| django-phonenumber-field | 9.1.0 | 2026-12-15 | yes | yes | yes (5.2, 6.0, 6.1) | pypi | 2026-12-20 |
| openpyxl | 3.1.5 (**no release since 2024-06-28**) | 2024-06-28 | classifier lag (3.11) | classifier lag | n/a | pypi | 2026-12-20 |
| Pillow | 13.0.0 | 2026-10-16 | yes | yes (cp314 and cp314t wheels) | n/a | pypi | 2026-12-20 |
| gunicorn | 27.0.1 | 2026-11-12 | yes | classifier lag (pure Python). Its Docker images use 3.14 | n/a | pypi, gunicorn.org/news | 2026-12-20 |
| uvicorn | 0.58.0 | 2026-12-16 | yes | yes | n/a | pypi | 2026-12-20 |
| granian | 2.8.10 | 2026-12-03 | yes | yes (cp314 wheels) | n/a | pypi | 2026-12-20 |
| sentry-sdk | **3.1.0** (new major; 3.0.0 on 2026-11-23). 2.x is still releasing (2.78.0, 2026-12-09) | 2026-12-10 | yes | yes | Django integration present; 6.1 explicitly UNVERIFIED | pypi, github getsentry/sentry-python releases | 2026-12-20 |
| django-debug-toolbar | 9.0.0 | 2026-12-07 | yes | yes | yes (5.2, 6.0, 6.1) | pypi | 2026-12-20 |
| django-environ | 0.14.0 | 2026-06-18 | yes | yes | classifier lag (up to 6.0) | pypi | 2026-12-20 |
| environs | 15.3.0 (uses marshmallow>=4; `[django]` extra) | 2026-12-08 | yes | yes | n/a | pypi | 2026-12-20 |
| pytest | 9.2.0 | 2026-10-27 | yes | yes | n/a | pypi | 2026-12-20 |
| pytest-django | 4.14.0 | 2026-08-10 | yes | yes | classifier lag (declares 5.2, 6.0). The changelog doesn't mention 6.1 | pypi, pytest-django changelog | 2026-12-20 |
| factory_boy | 3.3.3 (**no release since 2025-02-03**) | 2025-02-03 | yes | classifier lag | classifier lag (up to 5.1) | pypi | 2026-12-20 |
| playwright (Python) | 1.66.1 | 2026-12-18 | yes | yes | n/a | pypi | 2026-12-20 |
| pytest-playwright | 0.10.0 | 2026-10-08 | yes | classifier lag | n/a | pypi | 2026-12-20 |
| axe-playwright-python | 0.1.10 (bundles axe-core 4.14.1) | 2026-11-30 | yes | yes | n/a | pypi, github pamelafox/axe-playwright-python | 2026-12-20 |
| axe-core (npm) | 4.14.1 | 2026-11-16 | — | — | — | registry.npmjs.org/axe-core | 2026-12-20 |
| ruff | 0.17.8 | 2026-12-17 | yes | yes | n/a | pypi | 2026-12-20 |
| pre-commit | 4.7.0 (requires Python >=3.11) | 2026-10-12 | yes | UNVERIFIED (no classifiers) | n/a | pypi | 2026-12-20 |
| pip-audit | 2.10.1 | 2026-06-10 | yes | yes | n/a | pypi | 2026-12-20 |
| uv | **0.14.0** (has breaking changes, see notes) | 2026-12-17 | yes | yes | n/a | pypi, github astral-sh/uv releases, docs.astral.sh/uv | 2026-12-20 |
| Lucide (lucide-static) | **1.94.0** (1.0.0 released 2026-03-23), ISC license | 2026-12-17 | — | — | — | registry.npmjs.org/lucide-static, lucide.dev | 2026-12-20 |
| Mukta / Mukta Vaani | google/fonts `ofl/mukta`, `ofl/muktavaani`; OFL 1.1; weights 200-800 | repo last touched 2026-03-26 (metadata only) | — | — | — | github.com/google/fonts | 2026-12-20 |
| (FYI) django-htmx | 1.29.0 | 2026-08-05 | yes | yes | yes (5.2, 6.0, 6.1) | pypi | 2026-12-20 |
| (FYI) django-csp | 4.0 | 2025-04-02 | — | — | Not needed: CSP is built into Django 6.0+ | pypi | 2026-12-20 |
| (FYI) django-template-partials | 25.3 | 2025-11-14 | — | — | Not needed: built into Django 6.0+ | pypi | 2026-12-20 |

---

### 2. Notes per item

#### 2.1 Python: 3.13 vs 3.14. **Recommendation: use 3.14 (3.14.11).**

- Status from devguide.python.org/versions:
  - 3.14 is in **bugfix** status. Released 2025-10-07, EOL 2030-10.
  - 3.13 is in **security** status. Released 2024-10-07, EOL 2029-10.
  - 3.15 is in bugfix status. Released 2026-10-09, EOL 2031-10.
- **Surprise:** 3.13 is now security-fixes-only. The python.org release page for 3.13.18 (2026-10-25) says it is source-only and that "binary installers are no longer provided for it". **3.13.17 was the last 3.13 release with Windows installers.**
  - uv-managed Python (python-build-standalone) and Docker `python:3.13-slim-trixie` (updated 2026-12-19) still provide 3.13.18. The pin is workable, but new installs would start on a branch that no longer gets bug fixes.
- 3.14 is safe for this stack. Every native dependency ships cp314 wheels for Windows and manylinux x86_64:
  - psycopg-binary 3.3.10, Pillow 13.0.0, cffi 2.1.1, argon2-cffi-bindings (abi3), greenlet 3.5.6 (Playwright), brotli, fonttools, granian.
  - Django 6.1 supports Python 3.12-3.15.
  - The only gaps are trove-classifier lag on pure-Python packages: gunicorn, openpyxl, phonenumbers, django-storages, factory_boy, pytest-playwright and pre-commit. I found no reported 3.14 breakage for these, but that is UNVERIFIED in the sense that the maintainers haven't declared support.
- Windows: python.org says the traditional installer "is being replaced by our new install manager" (`py install 3.14`). It remains available through 3.14/3.15. With uv: `uv python install 3.14`.
- **Flag for the brief:** it says 3.13. I recommend changing it to 3.14 and recording the change as a decision.

#### 2.2 Django

- **6.1 is released.** 6.1.0 came out 2026-08-05; the latest patch is **6.1.4** (2026-12-02).
  - Mainstream support until April 2027; extended support until December 2027.
  - It supports Python 3.12, 3.13, 3.14, and 3.15 (3.15 added in 6.1.3).
- **6.2 LTS:** planned April 2027. Mainstream support to December 2027, extended support to **April 2030**.
- **5.2 LTS:** latest 5.2.20. Mainstream support ended 2025-12-03; extended support ends **April 2028**.
- **Surprise:** Django has moved to calendar versioning (DEP 20). The roadmap after 6.2 lists "2028" (January 2028), not "7.0". Warnings are renamed from `RemovedInDjango70Warning` to `RemovedInDjango2028Warning`.
- Upgrade path: 6.1 is non-LTS and its security support ends December 2027. Plan to move to 6.2 LTS (April 2027) by late 2027.

**Built-in CSP (new in 6.0; refined in 6.1).** Sources: docs.djangoproject.com/en/6.1/ref/csp/ and /howto/csp/.

- Middleware: `django.middleware.csp.ContentSecurityPolicyMiddleware`.
- Settings:
  - `SECURE_CSP` sets the enforced policy. Default `{}`.
  - `SECURE_CSP_REPORT_ONLY` sets the report-only policy. Default `{}`.
  - They can be used together. Django does not receive or store violation reports; you need your own endpoint for `report-uri`.
- Constants in `django.utils.csp.CSP`:
  - `NONE`, `SELF`, `REPORT_SAMPLE`, `STRICT_DYNAMIC`
  - `UNSAFE_EVAL`, `UNSAFE_HASHES`, `UNSAFE_INLINE`, `WASM_UNSAFE_EVAL`
  - `NONCE`: a sentinel that the middleware replaces with a per-request nonce.
- Nonces:
  - Add `CSP.NONCE` to `script-src` and/or `style-src`.
  - Enable the context processor `django.template.context_processors.csp`. It provides `{{ csp_nonce }}`, which is generated lazily.
  - **6.1 adds `{% csp_nonce_attr %}`** for `<script src>` and `<link rel=stylesheet>`, and `{% csp_nonce_attr form.media %}` for form media.
  - 6.1 also adds nonces to admin and built-in templates, plus system check `security.W027` (it warns if `CSP.NONCE` is used without the context processor).
- Per-view overrides: `django.views.decorators.csp.csp_override(config)` and `csp_report_only_override(config)`. They **replace** the base policy rather than merging with it; `{}` disables the header.
- Caching: never cache full responses that contain a nonce, whether in cache middleware or a CDN.
- Inline `style="..."` attributes are not covered by nonces. Avoid them, or they will need `'unsafe-hashes'`/`'unsafe-inline'`. This is my reading of CSP semantics; the Django docs don't cover it.

Config example, assembled from the docs' snippets:

```python
from django.utils.csp import CSP

MIDDLEWARE = [
    # ...
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
]

SECURE_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF, CSP.NONCE],
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE],  # docs example; for us prefer [CSP.SELF, CSP.NONCE]
    "img-src": ["data:", CSP.SELF],
    "frame-src": [CSP.NONE],
}
## Optional, for rollout:
SECURE_CSP_REPORT_ONLY = {"default-src": [CSP.SELF], "report-uri": "/path/to/reports-endpoint/"}

TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "OPTIONS": {"context_processors": [
        # ...
        "django.template.context_processors.csp",
    ]},
}]
```

```html
<script nonce="{{ csp_nonce }}">/* inline allowed */</script>
<script src="{% static 'js/app.js' %}" {% csp_nonce_attr %}></script>
<link rel="stylesheet" href="{% static 'css/app.css' %}" {% csp_nonce_attr %}>
```

**Template partials (new in 6.0, built in).**
- `{% partialdef name %}…{% endpartialdef %}` defines a fragment. Add `inline` to also render it where it is defined. `{% partial name %}` reuses it.
- A view can render only the fragment with `render(request, "authors.html#user-info", ctx)`; `{% include "authors.html#user-info" %}` also works.
- How this helps htmx: one template holds the full page and its swappable fragments. The view returns `page.html#fragment` when `request.headers["HX-Request"]` is set, which avoids separate `_partial.html` files and duplicated markup.
- The separate `django-template-partials` package is no longer needed.

**Other 6.1 changes relevant to us** (from the 6.1 release notes):
- `QuerySet.fetch_mode()`: `FETCH_PEERS` avoids N+1 queries, and `FETCH_RAISE` is useful in tests to catch lazy loads.
- `on_delete=DB_CASCADE`, `DB_SET_NULL` and `DB_SET_DEFAULT` delete at the database level. These skip delete signals; audit logs must not rely on them.
- `UUID7` database function.
- `DecimalField` no longer requires `max_digits`/`decimal_places` on PostgreSQL. Money fields should still set them explicitly.
- New **`MAILERS`** setting. `EMAIL_BACKEND`, `EMAIL_HOST` and the other `EMAIL_*` settings are now deprecated, so new code should use `MAILERS`.
- `RedirectView.preserve_request`; PBKDF2 iterations raised to 1.5M; `BLANK_CHOICE_LABEL` gives a more accessible blank choice; `select_related()` with no arguments is deprecated.
- Django 6.0 also added the built-in `django.tasks` framework. The 6.1 notes mention `task()` kwargs and pickling. Not researched further here.

#### 2.3 psycopg / PostgreSQL

- Django 6.1 needs **psycopg 3.1.12+** (or psycopg2 2.9.9+, which "is likely to be deprecated"). It supports **PostgreSQL 15+**; PG 14 was dropped in 6.1.
- Pooling: `DATABASES[...]["OPTIONS"]["pool"] = True` or a dict of options. It requires `psycopg[pool]` and **`CONN_MAX_AGE = 0`**. Use the pool's `max_lifetime` instead.
- Server-side binding is opt-in with `"server_side_binding": True`.
- psycopg install advice (psycopg.org/psycopg3/docs/basic/install.html):
  - `psycopg[binary]` is "the default for most users". It bundles libpq, so it is easiest on Windows and for development.
  - `psycopg[c]` "is the preferred way to install Psycopg for a production site". It needs a compiler, `pg_config` and the libpq headers.
  - Pure `psycopg` needs a system libpq.
  - **Pragmatic choice:** `psycopg[binary,pool]` everywhere. Optionally use `[c,pool]` in the Linux production image.
- Version-range wording differs between sources. The psycopg docs say Python 3.11-3.15 and PostgreSQL 10-19; PyPI `requires_python` is `>=3.10`.
- PostgreSQL 19.0 was released 2026-11-19; the other current minors are 18.7, 17.12, 16.16 and 15.20 (2026-11-12).
  - **Recommend PostgreSQL 18 for production now.** 19 is four weeks old and hosting support may lag; that part is my judgement.
  - Django declares "15 and higher" with no upper bound. Whether Django's CI tests PG 19 is UNVERIFIED.

#### 2.4 WeasyPrint

- 70.0 (2026-09-08) is a **security release** (CVE-2026-55073: no longer renders EPS images, and always uses the URL fetcher). 69.0 and 68.0 were also security releases.
  - 68.0 deprecated `default_url_fetcher()` in favour of the new `URLFetcher` class.
  - 69.0 replaced `--srgb` with `--output-intent=srgb`.
- Requirements: Python 3.10+ and **Pango 1.44.0+**. Python deps: pydyf, cffi, tinyhtml5, tinycss2, cssselect2, Pyphen, Pillow, fontTools.
- Debian (docs): install with pip in a virtualenv after `apt install libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0`. Ubuntu also needs `libharfbuzz0b`. Building without wheels also needs `libjpeg-dev libopenjp2-7-dev libffi-dev`.
- **Do not use `apt install weasyprint` on Debian 13 (trixie).** trixie ships WeasyPrint **62.3**, which predates the 68-70 security fixes. Only forky/sid have 70.0.
  - trixie's Pango is 1.56.3, well above 1.44, so pip install plus apt libraries works.
  - Docker `python:3.14-slim-trixie` exists (updated 2026-12-19).
- No official Docker image; the docs point to a community image.
- Windows dev: the docs say to install MSYS2 and run `pacman -S mingw-w64-ucrt-x86_64-pango`, then `pip install weasyprint`. `WEASYPRINT_DLL_DIRECTORIES` can point at the DLLs. A standalone executable is also offered, though antivirus tools often flag it.
  - **Simpler alternative:** do PDF work in Docker/WSL. This is my suggestion, not the docs'.
- For Devanagari/Gujarati shaping, Pango and HarfBuzz handle complex scripts. Embed the Mukta fonts via `@font-face` from local files.

#### 2.5 htmx. **Surprise: htmx 4.0 is stable.**

- htmx 4.0.0 was released 2026-08-28; the latest is **4.0.2** (2026-11-18).
  - npm keeps **2.0.11 on `latest`**, with 4.x on `next`. The htmx.org homepage says 4 will be marked latest "at some point in 2027".
  - The announcement says 2.x will be supported "indefinitely".
  - htmx.org documents 2.x (pinned 2.0.11); four.htmx.org documents 4.x.
- **Choice for us:** a new app could start on 4.x to avoid migrating later, or on 2.0.11 for maturity and ecosystem (django-htmx's vendored script, examples). This needs a decision.
- Breaking changes in 4.x:
  - It uses fetch() instead of XHR.
  - Attribute inheritance is opt-in: `hx-confirm:inherited`, `hx-headers:inherited`.
  - Events are renamed, e.g. `htmx:before:swap`.
  - History is no longer cached in localStorage.
  - `hx-vars` and `hx-prompt` are removed. `hx-disable` is renamed `hx-ignore`, and `hx-disable` now means "disable during request".
  - Morph swaps and `<hx-partial>` are built in.
  - An upgrade checker is available: `npx htmx.org@4.0.0 upgrade-check -- ./templates`.

CSP-related config, **htmx 2.x** (htmx.org/reference and /docs; defaults confirmed in the 2.0.11 source):

| Option | Default | Strict-CSP setting |
|---|---|---|
| `htmx.config.allowEval` | `true` | `false`. This disables trigger filters (`hx-trigger="click[ctrlKey]"`), `hx-on:*`, and `js:` prefixes in `hx-vals`/`hx-headers`. |
| `htmx.config.allowScriptTags` | `true` | `false`, so htmx doesn't execute `<script>` in swapped content. |
| `htmx.config.includeIndicatorStyles` | `true` | `false`, and ship the `.htmx-indicator` CSS ourselves. Otherwise it injects an inline `<style>`, which a nonce-only `style-src` blocks unless `inlineStyleNonce` is set (source line 5136). |
| `htmx.config.inlineScriptNonce` | `''` | Prefer to leave unset. When set, htmx stamps the nonce on every script in swapped responses, which effectively trusts any script in a response. That is my analysis of the source (line 556). |
| `htmx.config.inlineStyleNonce` | `''` | Only needed if indicator styles stay on. |
| `htmx.config.selfRequestsOnly` | `true` | Keep `true`. |

- Set config via `<meta name="htmx-config" content='{"allowEval":false,"allowScriptTags":false,"includeIndicatorStyles":false}'>`, or in JS before htmx initialises.

**htmx 4.x** (four.htmx.org/docs, and the 4.0.2 source):
- `allowEval`, `allowScriptTags` and `selfRequestsOnly` **no longer exist**.
- `htmx.config.mode` defaults to `'same-origin'` (fetch mode). Per-element `hx-config` can't override it.
- `includeIndicatorCSS` (renamed) is `true` and now uses a constructable stylesheet (`adoptedStyleSheets`), not an inline `<style>`. That is probably CSP-friendly; UNVERIFIED in browsers.
- `inlineScriptNonce` is still there.
- Eval-based features (`hx-on`, `js:` values, trigger filters) use `new Function()`. The docs say "If you don't use them you can omit `unsafe-eval` from your CSP entirely".
- An optional `hx-csp` extension gates htmx attribute processing behind a per-request nonce. Its `safeEval` option replaces `new Function()` with nonce-based script injection.
- htmx 4 creates a Trusted Types policy named `htmx`.
- `morphIgnore` can include `"style"` under strict CSP.

**CSRF with Django:**
- Django docs: send the token in the `X-CSRFToken` header (name set by `CSRF_HEADER_NAME`). If `CSRF_COOKIE_HTTPONLY` or `CSRF_USE_SESSIONS` is on, read the token from the DOM.
- htmx 2: put it on `<body>`. The django-htmx docs use `<body hx-headers='{"x-csrftoken": "{{ csrf_token }}"}'>`; the htmx docs show the same pattern. With `hx-boost`, `<body>` may not be replaced, so the token must not rotate mid-session or must live on an element that gets swapped.
- **htmx 4: must be `hx-headers:inherited='…'`** on `<html>` or `<body>`. Without `:inherited`, child requests don't send it and Django returns 403.
- No `eval` is involved, so this is CSP-safe.

#### 2.6 django-allauth 65.23.2 (2026-12-17)

**Phone login: yes.** Source: docs.allauth.org/en/latest/account/phone.html, plus a read of the 65.23.2 wheel source.
- Settings: `ACCOUNT_LOGIN_METHODS = {"phone"}` or e.g. `{"phone", "email"}`, and `ACCOUNT_SIGNUP_FIELDS = ["phone*", "password1*", "password2*"]`. Email can be omitted.
- You must implement these adapter methods: `get_phone(user)` (returns `(phone, verified)` or None), `set_phone`, `set_phone_verified`, `get_user_by_phone`, `send_verification_code_sms`, and `send_unknown_account_sms` (used when enumeration prevention is on). The default adapter raises `NotImplementedError`.
- Default form field: `<input type="tel">`, E.164. It can be swapped via `phone_form_field()` (e.g. django-phonenumber-field) and `clean_phone()`.
- Phone settings and defaults:
  - `ACCOUNT_PHONE_VERIFICATION_ENABLED` = True
  - `…_MAX_ATTEMPTS` = 3
  - `…_TIMEOUT` = 900 s
  - `…_SUPPORTS_CHANGE` = False
  - `…_SUPPORTS_RESEND` = False
  - `…_CODE_FORMAT`

**Phone login without SMS: works in the code, but the docs don't describe it (verified by reading source, not tested).**
- With `password1` in `SIGNUP_FIELDS`, `LoginForm` authenticates phone + password through `AuthenticationBackend._authenticate_by_phone`.
- `PhoneVerificationStage.handle()` skips the verification step when `verified or not app_settings.PHONE_VERIFICATION_ENABLED`. So `ACCOUNT_PHONE_VERIFICATION_ENABLED = False` gives password login with no SMS.
- `send_verification_code_sms` can then be a no-op or raise.
- Caveats:
  - **Password reset in allauth is email-based.** `ResetPasswordForm` has only an email field. Phone-only users without SMS need another reset path, such as staff-assisted reset or an optional email.
  - Login-by-code and reauthentication by code to a phone (65.22) need SMS.
  - Unverified phone numbers also mean anyone can sign up with someone else's number. That is a product and security decision.

**MFA (`allauth.mfa`, extra `django-allauth[mfa]`, which pulls qrcode and fido2):**
- `MFA_SUPPORTED_TYPES` defaults to `["recovery_codes", "totp"]`; WebAuthn/passkeys are optional.
- Settings include `MFA_TOTP_PERIOD`/`DIGITS`/`ISSUER`/`TOLERANCE` and recovery-code count/digits.
- Recent fixes: 65.22.0 fixed brief TOTP code reuse within the tolerance window, and 65.21.0 added `MFA_REAUTHENTICATION_REQUIRED`.

**Rate limits:**
- Defaults are in the 65.23.2 source; `ACCOUNT_RATE_LIMITS = False` disables them:
  - `login`: `30/m/ip`
  - `login_failed`: `10/m/ip,5/300s/key`
  - `signup`: `20/m/ip`
  - `reset_password`: `20/m/ip,5/m/key`
  - `change_password`: `5/m/user`
  - `change_phone`: `1/m/user`
  - `verify_phone`: `1/30s/key,3/m/ip`
  - `request_login_code`: `20/m/ip,3/m/key`
  - `reauthenticate`: `10/m/user`
- Rate limits and TOTP use the **Django cache**. Use a shared cache (database or Redis) in production; per-process LocMemCache makes limits per-worker. The per-worker effect is my inference.
- 65.21.1 and 65.23.0 fixed rate-limit bypasses.

**Headless:** the `allauth.headless` app (extra `[headless]`) provides a JSON API for SPA/mobile clients with an OpenAPI spec and DRF/Ninja auth classes. We don't need it for a server-rendered htmx app.

**Security cadence:** almost every 65.2x release contains security fixes, so pin and update often.

**django-otp alternative:** 1.8.1 (2026-12-10) needs Django>=5.2.
- It provides TOTP/HOTP/static/email devices and an async-capable `OTPMiddleware` (1.7.0).
- 1.7.3 improved CSP compatibility on admin pages; 1.8.0/1.8.1 shipped admin security fixes.
- Python/Django-6.1 classifiers are missing (UNVERIFIED).
- With allauth already present, `allauth.mfa` is the simpler single stack. Use django-otp only if allauth isn't used.

#### 2.7 Infrastructure libraries

- **django-storages 1.14.6:** stale on PyPI (April 2025). Master has Django 6.0 / Py 3.14 classifiers, but that is unreleased. It is pure Python and uses `STORAGES`. It probably works with 6.1 but is UNVERIFIED; test the S3 backend early. boto3 is 1.45.5.
- **whitenoise 6.12.0:** Django 6.1 support is listed under "Unreleased" in the changelog. Use `whitenoise.storage.CompressedManifestStaticFilesStorage` via `STORAGES["staticfiles"]`. The Unreleased section also fixes a Windows `collectstatic` crash with `WHITENOISE_KEEP_ONLY_HASHED_FILES`.
- **argon2-cffi 25.1.0:** add `django.contrib.auth.hashers.Argon2PasswordHasher` first in `PASSWORD_HASHERS`.
- **phonenumbers 9.0.45 and django-phonenumber-field 9.1.0:** the latter declares Django 5.2/6.0/6.1 and has `[phonenumbers]` and `[phonenumberslite]` extras.
- **openpyxl 3.1.5:** last release June 2024 (repo on foss.heptapod.net). It is pure Python and works in practice, but is unmaintained on PyPI. Classifiers stop at 3.11; 3.14 support is UNVERIFIED.
- **Pillow 13.0.0:** requires Python >=3.11.
- **gunicorn 27.0.1:**
  - 25.1.0 **promoted gunicorn's own ASGI worker to stable**.
  - 25.0.0 and 26.0.0 removed the eventlet worker.
  - 27.0.0 has strict-HTTP breaking changes (it rejects `Transfer-Encoding` not ending in `chunked`).
  - For a sync Django app, gunicorn with `gthread` or `sync` workers is the boring choice.
- **uvicorn 0.58.0 / granian 2.8.10:**
  - uvicorn is only relevant if we go ASGI.
  - granian (Rust; WSGI + ASGI; cp314 wheels) is a reasonable alternative but less battle-tested with Django ops tooling. That is my judgement.
  - No need for ASGI unless we add SSE/websockets.
- **sentry-sdk:** **3.x is a new major** (3.0.0 on 2026-11-23, 3.1.0 on 2026-12-10). 2.x is still being released (2.78.0 on 2026-12-09). I could not retrieve the 3.0 breaking-changes list or migration guide (UNVERIFIED). 3.1.0 filters `sensitive_post_parameters` from Django request data.
- **django-debug-toolbar 9.0.0:** Django 5.2/6.0/6.1. Whether its injected JS/CSS works under our CSP is UNVERIFIED; it is dev-only anyway.
- **django-environ 0.14.0 vs environs 15.3.0:**
  - environs is more actively released (Dec 2026), uses marshmallow 4, and has a `[django]` extra (dj-database-url etc.).
  - django-environ classifiers stop at Django 6.0.
  - Either works; environs is the safer bet on activity.

#### 2.8 Testing and quality

- Versions: pytest 9.2.0, pytest-django 4.14.0, factory_boy 3.3.3, playwright 1.66.1, pytest-playwright 0.10.0, axe-playwright-python 0.1.10, ruff 0.17.8, pre-commit 4.7.0, pip-audit 2.10.1.
  - pytest-django's changelog doesn't mention Django 6.1.
  - factory_boy is stale (Feb 2025), but it is the de-facto standard; it is pure Python and should be fine (UNVERIFIED).
  - axe-playwright-python bundles axe-core 4.14.1, which is current.
- **uv 0.14.0** (2026-12-17). Its breaking changes:
  - It uses the OS certificate store on Windows and macOS (`--tls-ca-store bundled` reverts).
  - It uses a content-addressed cache.
  - It refuses lockfile revision downgrades.
  - `UV_LOCKED`/`UV_FROZEN` fail for scripts without a lockfile.
- Windows install (docs.astral.sh/uv):
  ```powershell
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  # pinned:
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/0.14.0/install.ps1 | iex"
  # or: winget install --id=astral-sh.uv -e   |  scoop install main/uv
  uv self update
  ```

#### 2.9 Icons and fonts

**Lucide:** 1.94.0. It went 1.0 on 2026-03-23 and releases almost daily; license ISC.
- The npm package `lucide-static` ships `sprite.svg`, e.g. `https://unpkg.com/lucide-static@1.94.0/sprite.svg`.
  - The full sprite is **~646 KB with 2,524 `<symbol id="icon-name">`**, so build a subset sprite of only the icons we use.
  - Use it as `<svg width="24" height="24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><use href="/static/icons/sprite.svg#alarm-clock-check"/></svg>` (pattern from lucide.dev/guide/static/svg-sprite).
  - An external sprite on the same origin is CSP-friendly (`img-src` isn't needed for `<use>` on the same origin; UNVERIFIED across all browsers).
- Individual SVGs are in `lucide-static/icons/*.svg`. That path is UNVERIFIED (not on the doc page, inferred from the package convention).

**Mukta and Mukta Vaani (Ek Type).**

| | Mukta | Mukta Vaani |
|---|---|---|
| google/fonts path | `ofl/mukta/` | `ofl/muktavaani/` |
| Upstream | github.com/EkType/Mukta | github.com/EkType/Mukta |
| Primary script and subsets | Devanagari, plus latin, latin-ext | Gujarati, plus latin, latin-ext |
| Weights (static TTFs, no italics, no variable font) | 200, 300, 400, 500, 600, 700, 800 (ExtraLight to ExtraBold) | 200, 300, 400, 500, 600, 700, 800 (ExtraLight to ExtraBold) |
| License | SIL OFL 1.1 (`OFL.txt` in each folder) | SIL OFL 1.1 (`OFL.txt` in each folder) |

Sibling families also exist: `ofl/muktamahee` (Gurmukhi) and `ofl/muktamalar` (Tamil).

**`tnum`: verified by parsing the GSUB tables of `Mukta-Regular.ttf` and `MuktaVaani-Regular.ttf` downloaded from google/fonts main.**
- Both fonts **have `tnum`**, along with `onum`, `frac`, `numr`, `dnom`, `sups`, `subs`, `smcp`, `ss01`, `salt`, `liga` and `kern`. Mukta also has `ss02` and `ss03`.
- **But `tnum` covers only the Latin digits 0-9** (plus their oldstyle variants). It does **not** cover Devanagari digits (U+0966-096F) or Gujarati digits (U+0AE6-0AEF).
- All digit sets are proportional by default. Measured advance widths for Mukta Regular:
  - Latin: 575/364/483/…
  - Devanagari: 512/456/497/…/625
  - Gujarati (Mukta Vaani): 571/461/…/598
- So `font-variant-numeric: tabular-nums` aligns Latin digits only. **Native-script digit columns will not align.** Mitigations: show amounts with Latin digits, right-align without relying on tabular widths, or use a monospace fallback for numeric columns. This is a design decision.
- Only Regular was checked; other weights are assumed to be the same (UNVERIFIED).
- Self-host from the repo TTFs (convert or subset to WOFF2) rather than the Google Fonts CSS API. This keeps `font-src 'self'` and avoids any doubt about whether the API's subsetting drops `tnum`, which is UNVERIFIED.

#### 2.10 Known incompatibilities and risks with Python 3.13/3.14 and Django 6.1

1. No hard incompatibilities found. Every package resolves on Python 3.14 with wheels for native code.
2. Python 3.13 is security-only, with no new Windows binaries since 3.13.17. This argues for 3.14.
3. Some packages don't yet declare Django 6.1, so we should test them early:
   - whitenoise (6.1 support is unreleased)
   - django-storages (last release April 2025)
   - pytest-django (declares up to 6.0)
   - django-environ
   - factory_boy
   - django-otp (no classifiers)

   They are all pure Python and use stable Django APIs. Breakage is unlikely but UNVERIFIED.
4. htmx 4 vs 2 changes CSRF markup (`hx-headers:inherited`) and the CSP config option names. Pick one before writing templates.
5. allauth phone login without SMS works by setting `ACCOUNT_PHONE_VERIFICATION_ENABLED=False`. There is no phone-based password reset without SMS.
6. Debian trixie's apt WeasyPrint (62.3) is outdated. Install 70.0 via pip.
7. sentry-sdk 3.x is a fresh major. Pin to 3.1.x deliberately or stay on 2.x; the breaking changes are UNVERIFIED.
8. Django 6.1 deprecates the `EMAIL_*` settings in favour of `MAILERS`, and Django versions are now year-based ("2028" follows 6.2).
9. `DB_CASCADE` and the other DB-level `on_delete` options skip delete signals. Keep that in mind for audit trails.
10. Mukta's `tnum` doesn't cover Devanagari/Gujarati digits.

### 3. Sources (all fetched 2026-12-20)

- https://devguide.python.org/versions/
- https://www.python.org/downloads/
- https://www.python.org/downloads/release/python-31318/
- https://www.python.org/downloads/release/python-31411/
- https://www.djangoproject.com/download/
- https://docs.djangoproject.com/en/6.1/releases/6.1/
- https://docs.djangoproject.com/en/6.1/ref/csp/
- https://docs.djangoproject.com/en/6.1/howto/csp/
- https://docs.djangoproject.com/en/6.1/ref/settings/
- https://docs.djangoproject.com/en/6.1/ref/templates/language/#template-partials
- https://docs.djangoproject.com/en/6.1/ref/databases/
- https://docs.djangoproject.com/en/6.1/howto/csrf/
- https://www.psycopg.org/psycopg3/docs/basic/install.html
- https://www.postgresql.org/
- https://endoflife.date/api/{python,django,postgresql}.json (cross-check only)
- https://doc.courtbouillon.org/weasyprint/stable/first_steps.html
- https://doc.courtbouillon.org/weasyprint/stable/changelog.html
- https://sources.debian.org/api/src/{pango1.0,weasyprint}/
- https://hub.docker.com/v2/repositories/library/python/tags/
- https://github.com/bigskysoftware/htmx/releases
- https://htmx.org/ , https://htmx.org/docs/ , https://htmx.org/reference/
- https://four.htmx.org/docs/
- https://four.htmx.org/announcements/2026-08-28-htmx-4.0.0-is-released
- unpkg htmx.org@2.0.11 and @4.0.2 `dist/htmx.js` (source inspection)
- https://django-htmx.readthedocs.io/en/latest/tips.html
- https://docs.allauth.org/en/latest/account/phone.html
- https://docs.allauth.org/en/latest/account/configuration.html
- https://docs.allauth.org/en/latest/release-notes/recent.html
- django_allauth-65.23.2 wheel (source inspection)
- https://django-otp-official.readthedocs.io/en/latest/changes.html
- https://whitenoise.readthedocs.io/en/latest/changelog.html
- https://pytest-django.readthedocs.io/en/latest/changelog.html
- https://gunicorn.org/news/
- https://github.com/getsentry/sentry-python/releases
- https://github.com/astral-sh/uv/releases
- https://docs.astral.sh/uv/getting-started/installation/
- https://github.com/jschneier/django-storages (pyproject on master)
- https://github.com/pamelafox/axe-playwright-python
- https://lucide.dev/guide/packages/lucide-static
- https://lucide.dev/guide/static/svg-sprite
- https://registry.npmjs.org/{htmx.org,lucide-static,axe-core,@axe-core/playwright}
- https://github.com/google/fonts/tree/main/ofl/mukta and /ofl/muktavaani (METADATA.pb, OFL.txt, TTFs)
- https://pypi.org/pypi/{package}/json for every Python package listed

---

## Part B. Architecture research (Phase 0)

Scope: multi-tenant Django 6.1 + PostgreSQL app for small Indian businesses, built and run by one student developer, about 10–500 tenants.
All sources checked 2026-12-20 unless noted. Items marked **UNVERIFIED** were not confirmed against a primary source or by a test.

Background facts that affect everything below:
- Django 6.1 was released 5 Aug 2026. It supports Python 3.12–3.15 and **PostgreSQL 15 or newer**. It adds `UUID4` and `UUID7` database functions. [Django 6.1 release notes](https://docs.djangoproject.com/en/6.1/releases/6.1/) (checked 2026-12-20)
- The current PostgreSQL docs are for version 19. `uuidv7()` exists natively from PG 18.
- Python 3.14.6 is installed locally, and `uuid.uuid7()` works there (tested locally 2026-12-20).

---

### 1. Multi-tenancy

#### Options compared

| | (a) Shared schema + `business_id` FK + scoped managers | (b) Schema-per-tenant (django-tenants) | (c) PostgreSQL RLS as an extra layer |
|---|---|---|---|
| Isolation | Application-level. One missed `.filter()` leaks data unless the manager fails closed | Strong. `search_path` per request | Database-level, fails closed (default deny) |
| Migrations | One run | One run **per schema**. 500 tenants means 500 `migrate` runs. A parallel executor exists (`--executor=multiprocessing`, default 2 processes) | One run, plus a policy per tenant table |
| Cross-tenant platform admin and reporting | Easy | Hard. You must loop over schemas | Needs a bypass role or setting |
| Ops for one developer | Lowest | Highest: routing by domain or subdomain, tenant creation runs migrations, Celery needs tenant-aware tasks, tests need `TenantTestCase` | Medium: two DB roles, pooling care, tests must run as the non-owner role |
| Library health | django-scopes 2.2.0, 12 Nov 2026 (classifiers: Django 5.2, 6.0, **6.1 not declared**) | django-tenants 4.1.3, 2 Dec 2026 (Django 5.2, 6.0, 6.1) | django-rls-tenants 1.7.0, 11 Nov 2026 (first release Mar 2026, young) |

Sources: [django-scopes on GitHub](https://github.com/raphaelm/django-scopes), [django-scopes PyPI JSON](https://pypi.org/pypi/django-scopes/json), [django-tenants docs](https://django-tenants.readthedocs.io/en/latest/), [django-tenants usage docs](https://django-tenants.readthedocs.io/en/latest/use.html), [django-tenants PyPI JSON](https://pypi.org/pypi/django-tenants/json), [django-multitenant](https://github.com/citusdata/django-multitenant) and its [PyPI JSON](https://pypi.org/pypi/django-multitenant/json), [django-rls-tenants PyPI JSON](https://pypi.org/pypi/django-rls-tenants/json). All checked 2026-12-20.

**django-tenants caveats (from its docs):**
- `search_path` is set on every DB operation. The docs say this "can take considerable time" at high volume, and `TENANT_LIMIT_SET_CALLS` exists to reduce it.
- `delete_tenant` drops the schema even when `auto_drop_schema=False`.
- Saving a tenant runs migrations synchronously.

The benefits (per-tenant restore, hard isolation) don't justify these costs at 10–500 tenants run by one person.

**django-multitenant (Citus):**
- Last release is 4.1.1 (Dec 2023). Its compatibility table stops at Django 4.2.
- Unscoped queries run unscoped. They don't raise an error.
- **Reject**: it's stale and fails open.

**django-scopes** is the closest match to what we need:
- `ScopedManager(business='business')` raises `ScopeError` when a query runs outside `with scope(business=...)`.
- `scopes_disabled()` provides an explicit escape hatch, and it is active during migrations.
- It ships `SafeModelChoiceField`, because default ModelForm choice fields would query unscoped.

Documented friction points:
- Django admin needs custom middleware.
- Test runner setup must be patched, and tests often need `scopes_disabled()`.
- django-filter queries at filterset build time.
- Uniqueness checks (`validate_unique`, ModelForms) may need `scopes_disabled()`.
- `select_for_update()` locks joined tables. Use `of=("self",)`.

Its classifiers don't list Django 6.1 (**UNVERIFIED whether it works on 6.1**). The library is small (a manager plus a ContextVar), so if it breaks we can vendor it or write our own ~80-line equivalent.

#### RLS details and pitfalls (if we add it)

**PostgreSQL facts** ([PG docs: Row Security Policies](https://www.postgresql.org/docs/current/ddl-rowsecurity.html), checked 2026-12-20):
- Superusers and `BYPASSRLS` roles **always** bypass RLS.
- Table owners bypass it unless the table has `ALTER TABLE ... FORCE ROW LEVEL SECURITY`.
- With RLS enabled and no policy, nothing is visible (default deny).
- If `WITH CHECK` is omitted, it defaults to the `USING` expression.
- **Unique, primary key and foreign key checks always bypass RLS** (a "covert channel"). So every unique constraint on tenant data must include `business_id`. Otherwise a uniqueness error reveals that another tenant has a value.

**Concrete pitfalls for Django:**

1. **Session vs transaction scope.**
   - `set_config('app.current_business', '42', false)` is session-scoped and survives on pooled connections. That covers Django persistent connections (`CONN_MAX_AGE`), Django 5.1+ native psycopg pool (`OPTIONS["pool"]`), and PgBouncer transaction mode. The next request on that connection would see the wrong tenant.
   - Use `set_config(..., true)` (same as `SET LOCAL`) inside a transaction.
   - The django-rls-tenants docs spell out the same thing. Its default session mode needs reset hooks, and its `USE_LOCAL_SET=True` mode is the pooling-safe one. The psycopg pool rolls back transactions but does **not** clear session GUCs.
   - Sources: [django-rls-tenants connection pooling guide](https://dvoraj75.github.io/django-rls-tenants/guides/connection-pooling), [dev.to article by the same author](https://dev.to/dvoraj75/why-postgresql-row-level-security-is-the-right-approach-to-django-multitenancy-3e1m). Checked 2026-12-20.
2. **`ATOMIC_REQUESTS` opens the transaction around the view, not around middleware.**
   - A `SET LOCAL` issued in middleware runs in its own autocommit transaction and is lost immediately.
   - So tenant middleware must open `transaction.atomic()` itself and call `set_config(..., true)` inside it. Alternatively, use `connection.execute_wrapper()` to inject it at the start of each transaction.
   - Streaming responses that query after the view returns are outside that transaction.
   - (Reasoned from Django's documented `ATOMIC_REQUESTS` behaviour. Implementation detail **UNVERIFIED by test**.)
3. **Empty-string trap.**
   - After a transaction-local custom setting ends, the GUC still exists in that session. `current_setting('app.current_business', true)` then returns `''`, not NULL.
   - `''::bigint` raises an error. Write policies as `business_id = NULLIF(current_setting('app.current_business', true), '')::bigint`.
   - Sources: [pgsql-bugs thread on transaction-local settings becoming ''](https://www.postgresql.org/message-id/CA%2BQ86ij0KDCB0G45G509-8q0DNR611gcKG-sSM83GA1EBL7boA%40mail.gmail.com), [Tom Lane on missing_ok](https://postgresql.org/message-id/392925.1673397546%40sss.pgh.pa.us), [dev.to "two traps"](https://dev.to/wenceslaudev/postgres-rls-multi-tenancy-two-traps-that-silently-disable-your-policies-5gn8). Checked 2026-12-20.
4. **Roles.** Use three roles:
   - `app_owner` owns the tables and runs migrations.
   - `app_user` runs the web app and Celery. It is not the owner, has no `BYPASSRLS`, and is not a superuser.
   - Optionally `app_admin` has `BYPASSRLS` for platform-admin jobs and backups.
   - Local dev often connects as `postgres` (a superuser), where **RLS silently does nothing**. Alasco also hit a managed-DB admin user that always bypassed RLS. [Alasco: Django friends with Postgres RLS](http://alasco.tech/2024/03/28/django-and-row-level-security/), checked 2026-12-20.
5. **Migrations and data migrations** run as the owner. With `FORCE ROW LEVEL SECURITY` the owner is also filtered, so data migrations must either set a context or run as a `BYPASSRLS` role.
6. **Management commands and Celery tasks** have no request. Each needs an explicit `with tenant_context(business):` that opens the transaction and sets the GUC. Otherwise they see zero rows, which is the safe failure.
7. **Tests.**
   - The Django test runner usually connects as a superuser or owner, so RLS is bypassed and tests pass falsely.
   - Add dedicated tests that `SET ROLE app_user` inside the transaction and assert that cross-tenant reads return nothing.
   - `TestCase` wraps everything in one transaction, which interacts with `SET LOCAL`.
8. **Performance.**
   - Index `business_id`. In practice every tenant index should lead with it.
   - Supabase's guidance: an unindexed policy column turns reads into sequential scans, and you can wrap function calls in `(select ...)` so they are evaluated once per statement (initPlan). [Supabase RLS docs](https://supabase.com/docs/guides/database/postgres/row-level-security), checked 2026-12-20.
   - `current_setting()` is STABLE. Wrapping it in a subselect is cheap insurance.
   - **UNVERIFIED** whether it matters on PG 18/19 for this pattern.
9. **Referential integrity across tenants.**
   - RLS doesn't stop a row in tenant A from holding a foreign key to a row in tenant B, because FK checks bypass RLS.
   - Fix this with composite FKs `(business_id, id)`, or validate in the service layer.
   - Composite FKs are awkward in the Django ORM. Validating in services and tests is the realistic v1 approach.

#### Recommendation

**(a) Shared schema with a fail-closed scoped manager.** Use django-scopes, or vendor an equivalent if its Django 6.1 support lags. Add these rules from day 1:
- Every tenant table has `business = ForeignKey(Business, on_delete=PROTECT)`, NOT NULL and indexed. Composite indexes lead with `business_id`.
- Every unique constraint includes `business`.
- One middleware resolves the active business from the URL or session, checks membership, and enters `scope(business=...)` for the request.
- Admin, Celery and management commands use explicit `scope()` / `scopes_disabled()`.
- A test suite creates two businesses and asserts that every list, detail, update and delete URL returns 404 for the other tenant's objects. This is the most valuable test in the project.
- Write `ATOMIC_REQUESTS`-style transaction handling in our own middleware, so RLS can be added later without restructuring.

**Is RLS cheap enough for v1?**
- **Not as a launch blocker.** The SQL is about 3 lines per table, but the real cost is in roles, pooling, tests, Celery and commands. That is roughly 2–4 focused days plus ongoing test friction for one developer (estimate).
- Do the schema groundwork in v1: `business_id` on every table, tenant-inclusive unique constraints, separate DB owner and app roles from the start, and middleware that owns the transaction.
- Add RLS as a v1.x hardening step, first on the highest-value tables (customers, invoices, payments, stock).
- If added, use `set_config(..., true)` inside the request transaction, `NULLIF(...,'')`, `FORCE ROW LEVEL SECURITY`, and a non-owner, non-superuser app role.
- **Reject** schema-per-tenant and django-multitenant.

---

### 2. Authentication

#### What allauth can do for phone + password with no SMS

Sources (checked 2026-12-20): [allauth phone docs](https://docs.allauth.org/en/latest/account/phone.html), [allauth account configuration](https://docs.allauth.org/en/latest/account/configuration.html), [allauth rate limits](https://docs.allauth.org/en/latest/account/rate_limits.html), [allauth MFA configuration](https://docs.allauth.org/en/latest/mfa/configuration.html), [allauth usersessions configuration](https://docs.allauth.org/en/latest/usersessions/configuration.html), [allauth `forms.py`](https://raw.githubusercontent.com/pennersr/django-allauth/main/allauth/account/forms.py), [allauth `auth_backends.py`](https://raw.githubusercontent.com/pennersr/django-allauth/main/allauth/account/auth_backends.py), [allauth PyPI JSON](https://pypi.org/pypi/django-allauth/json). The latest release is 65.23.2, with classifiers for Django up to 6.1.

**Phone login:**
- Add `"phone"` to `ACCOUNT_LOGIN_METHODS`, for example `{"phone", "email"}`.
- You must write an adapter that implements storage: `get_phone`, `set_phone`, `set_phone_verified`, `get_user_by_phone`, and `send_verification_code_sms`. allauth provides no phone model.
- **Phone + password works.** From the source:
  - `LoginForm.clean()` takes the password path when a password is submitted.
  - The backend's `_authenticate_by_phone` calls `adapter.get_user_by_phone()`, then checks the password and `is_active`. It does **not** check verification.
  - The password field exists only if `password1` is in `ACCOUNT_SIGNUP_FIELDS`. That is odd when public signup is disabled.
  - If no password is submitted, the form falls back to the login-by-code (SMS) flow.
- **SMS can be skipped**: `ACCOUNT_PHONE_VERIFICATION_ENABLED = False` (default `True`) turns off mandatory verification at login and signup.
  - **UNVERIFIED**: whether any other flow still calls `send_verification_code_sms`, such as changing a phone number or code login. Our adapter could make it a no-op or raise.

**Other built-in features:**
- **Rate limits** (default `ACCOUNT_RATE_LIMITS`):
  - `login_failed` is `10/m/ip,5/5m/key`, and failed logins are blocked for the rest of the window.
  - `reset_password` is `20/m/ip,5/m/key`.
  - These limits don't protect the Django admin login.
- **MFA:** TOTP, recovery codes and WebAuthn.
  - `MFA_TRUST_ENABLED` and `MFA_TRUST_COOKIE_AGE` (default 14 days) cover "remember this device", which we'd set to 30 days.
  - **There is no setting to require MFA for certain users.** You would enforce it yourself with an adapter or middleware.
  - `MFA_ALLOW_UNVERIFIED_EMAIL=False` by default, so an account with an unverified email can't turn on MFA. Phone-only owners would hit this.
- **`allauth.usersessions`** tracks sessions, which gives "log out other devices".

**What we'd be fighting with allauth:**
1. Phone storage adapter plumbing.
2. Disabling public signup, email-management and verification pages we don't want.
3. **No invite flow.** Owner-generated set-password links must be custom anyway.
4. Password reset by email for owners only means overriding the reset form or adapter.
5. Required MFA for platform admin must be custom.
6. A large template and URL surface to restyle in Gujarati, Hindi and English.
7. The `password1` in `SIGNUP_FIELDS` coupling.

It's workable, but about half of our requirements are custom either way.

#### Built-in Django auth plus small libraries

- **Custom user:**
  - `USERNAME_FIELD = "phone"`, stored in E.164 and unique (django-phonenumber-field plus `phonenumbers` for parsing and validation).
  - `email = EmailField(null=True, blank=True)` with `UniqueConstraint(Lower("email"), name=...)`. PostgreSQL allows multiple NULLs.
  - A custom `ModelBackend` subclass accepts either phone (normalized to E.164 with default region IN) or email (case-insensitive) plus password.
- **Login lockout: django-axes 9.1.0** (changelog date 22 Nov 2026; classifiers Django 5.2, 6.0, 6.1). [django-axes configuration](https://django-axes.readthedocs.io/en/latest/4_configuration.html), [PyPI JSON](https://pypi.org/pypi/django-axes/json), checked 2026-12-20.
  - Settings: `AXES_FAILURE_LIMIT`, `AXES_COOLOFF_TIME`, `AXES_LOCKOUT_PARAMETERS` (for example `[["username", "ip_address"]]`), and `AXES_USERNAME_CALLABLE` to normalize phone or email to one key.
  - Use the database handler (default). Don't use per-process caches.
  - Behind a proxy, set `AXES_IPWARE_PROXY_COUNT` and `AXES_IPWARE_META_PRECEDENCE_ORDER` correctly, or IPs can be spoofed.
  - Axes only guards `authenticate()`.
- **Password-reset and invite endpoint throttles:** django-ratelimit 4.1.0 was last released Jul 2023 ([PyPI JSON](https://pypi.org/pypi/django-ratelimit/json)) and looks stale. I'd write a ~40-line cache-backed limiter keyed on IP and target, using the DB cache or Redis rather than locmem.
- **Password reset (owners only):** Django's `PasswordResetView` with a custom form whose `get_users()` returns only active owners with an email.
  - It already avoids revealing whether the email exists.
  - Tokens from `PasswordResetTokenGenerator` are invalidated by a password change or a new `last_login`. `PASSWORD_RESET_TIMEOUT` defaults to 3 days.
- **Staff set-password links shared on WhatsApp:**
  - Subclass `PasswordResetTokenGenerator` with a different `key_salt` and a shorter lifetime (for example 48 h). Create staff with `set_unusable_password()`.
  - The link is `/<uidb64>/<token>/`. It becomes single-use automatically because setting the password changes the hash the token depends on.
  - Also store an `Invite` row (created_by, expires_at, used_at, revoked_at) so owners can see and revoke links.
- **TOTP:** django-otp 1.8.1 (requires Django ≥5.2) with `otp_totp` and `otp_static` for recovery codes. [django-otp auth docs](https://django-otp-official.readthedocs.io/en/stable/auth.html), checked 2026-12-20.
  - It provides `OTPMiddleware`, `user.is_verified()`, `@otp_required(if_configured=True)` (optional MFA for owners) and `OTPAdminSite` (**required** 2FA for the platform admin site, with no extra code).
  - It has no built-in "trust this device". The docs point to django-agent-trust and django-otp-agents (**UNVERIFIED maintenance status**).
  - A signed, HttpOnly, 30-day cookie that binds `user_id`, a device-trust row id and a per-user secret version takes about 40 lines.
- **"Remember me 30 days":** Set `SESSION_COOKIE_AGE = 30 days`. Call `request.session.set_expiry(0)` when the box is unchecked.
- **"Log out all devices":**
  - Add `auth_epoch = PositiveIntegerField()` to the user. Override `get_session_auth_hash()` to mix it into the HMAC.
  - Increment it to invalidate every session, then call `update_session_auth_hash()` to keep the current one.
  - This uses Django's documented session-verification mechanism (password change logs out other sessions), extended with a counter.
  - Also clear device-trust rows.
  - **Pattern UNVERIFIED by test**: verify that overriding `get_session_auth_hash` is honoured by `SessionMiddleware` in 6.1.

#### Recommendation

**Use Django's built-in auth views with these additions:**
- a custom user model and backend
- django-axes for login lockout
- django-otp (TOTP + static codes, `OTPAdminSite`)
- a small in-house rate limiter
- our own invite and trusted-device code

Reasons:
- Every one of our unusual requirements (phone as username with no SMS, owner-only reset, WhatsApp invites, required 2FA for platform admin only) is custom under allauth too.
- Built-in views are a small, well-documented surface for one developer to own, test and translate.
- allauth's remaining unique wins (usersessions UI, MFA trust cookie) are each under 100 lines to build.

allauth (65.23.x) is a credible runner-up if we later want social login or passkeys. Its phone + password login does work with `ACCOUNT_PHONE_VERIFICATION_ENABLED=False`.

---

### 3. Indian number formatting and amount in words

#### What Django actually does

- **`NUMBER_GROUPING` supports Indian grouping.** The docs use `en_IN` as the example: `NUMBER_GROUPING = (3, 2, 0)`. The first group is 3, the next is 2, and a final `0` means "repeat the last size". A final `-1` means stop grouping. [Django settings: NUMBER_GROUPING](https://docs.djangoproject.com/en/dev/ref/settings/#number-grouping), checked 2026-12-20.
- **Algorithm** ([`django/utils/numberformat.py`](https://raw.githubusercontent.com/django/django/main/django/utils/numberformat.py), checked 2026-12-20):
  - It strips a leading `-` before grouping and re-adds it afterwards. Negatives therefore group correctly: `Decimal("-12345678.5")` with `decimal_pos=2` and `(3,2,0)` gives `-1,23,45,678.50`.
  - Decimals are formatted with `"{:f}"` (no float conversion).
  - With `decimal_pos`, it **truncates** extra fractional digits (it doesn't round) and pads with zeros.
  - Values smaller than the smallest shown place become `0`, so `-0.001` shows as `0.00`, not `-0.00`.
- **Locales:**
  - `hi/formats.py` sets `THOUSAND_SEPARATOR=","` and `DECIMAL_SEPARATOR="."`, but **`NUMBER_GROUPING` is commented out**. [Source](https://raw.githubusercontent.com/django/django/main/django/conf/locale/hi/formats.py).
  - `get_format()` falls back to `settings.NUMBER_GROUPING` when a locale module doesn't define it ([`django/utils/formats.py`](https://raw.githubusercontent.com/django/django/main/django/utils/formats.py)). So Hindi gets lakh grouping only if settings has `(3,2,0)`.
  - `en/formats.py` sets `NUMBER_GROUPING = 3`, which **overrides** settings.
  - **There is no `en_IN` locale and no `gu` locale in Django**. Neither has a `django/conf/locale/` directory, a `LANGUAGES` entry or a `LANG_INFO` entry ([locale dir](https://github.com/django/django/tree/main/django/conf/locale), [global_settings.py](https://raw.githubusercontent.com/django/django/main/django/conf/global_settings.py), [locale/__init__.py](https://raw.githubusercontent.com/django/django/main/django/conf/locale/__init__.py)).
  - To use Gujarati we must add `("gu", "ગુજરાતી")` to `LANGUAGES`, ship our own `locale/gu/LC_MESSAGES` catalogs, and patch `django.conf.locale.LANG_INFO` so `get_language_info("gu")` doesn't raise KeyError. Django's own strings (admin, validation messages) will stay untranslated in gu.
  - With `FORMAT_MODULE_PATH = ["config.formats"]` we can ship `formats/gu/formats.py` and `formats/en_IN/formats.py` (or override `en`) with `NUMBER_GROUPING = (3, 2, 0)`. Custom paths take precedence over Django's.
- **Gotchas:**
  - `USE_THOUSAND_SEPARATOR` is off by default.
  - Turning it on groups **every** number in templates, so a year renders as `2,026` and IDs get commas. You then need `|unlocalize` everywhere.
  - `localize()` of a bare `Decimal` doesn't pad, so `Decimal("1234.5")` renders `1,234.5`.
  - `floatformat:"2g"` forces grouping and pads to 2 places, using the active locale's grouping.
  - Invoices, PDFs and WhatsApp text are often rendered outside a request or in a different language than the UI, which makes locale-dependent formatting fragile.

#### Recommendation: write a custom, tested `inr` filter

- Keep `USE_THOUSAND_SEPARATOR = False`.
- Write one pure function `format_inr(value: Decimal, *, symbol=True, paise=True) -> str`:
  - `quantize(Decimal("0.01"), ROUND_HALF_UP)`
  - manual 3-2-2 grouping
  - sign handling `-₹1,23,456.00`, with an optional accounting style `(₹1,23,456.00)`
  - Latin digits by default, with an optional Gujarati or Devanagari digit mapping later
- Expose it as the `|inr` template filter and use the same function in PDF and WhatsApp generation.
- Test it with a table: 0, 0.005, 999, 1000, 99999, 100000, 12345678.9, 1e12, negatives, `-0.001`, and `None`/empty.
- Optionally cross-check in tests against Babel (CLDR has the `#,##,##0.###` pattern for en_IN, hi and gu). **UNVERIFIED, not checked this session.**
- Still add the format modules with `(3,2,0)`, so any accidental `floatformat:"2g"` is also Indian-grouped.

#### Amount in words

- **num2words** ([GitHub](https://github.com/savoirfairelinux/num2words), [PyPI](https://pypi.org/project/num2words/), checked 2026-12-20):
  - The latest release is **0.5.14 (17 Dec 2024)**. It has `en_IN` with "lakh" (10^5) and "crore" (10^7) ([lang_EN_IN.py](https://raw.githubusercontent.com/savoirfairelinux/num2words/master/num2words/lang_EN_IN.py)).
  - Hindi (`hi`) was merged on master on 9 Jan 2025 but is **not in a release**. The last master commit was 30 May 2025.
  - **No Gujarati.**
  - `en_IN` currency output for INR (rupees/paise) is **UNVERIFIED**, since `lang_EN_IN.py` defines no `CURRENCY_FORMS`.
  - Behaviour above 99 crore ("hundred crore" vs "arab") is **UNVERIFIED**.
- **Recommendation: write our own** `amount_in_words(Decimal, lang)`. It's about 100 lines plus tables.
  - **English:** units and tens plus the thousand, lakh and crore scale.
    - Example: "Rupees Twelve Lakh Thirty-Four Thousand Five Hundred Sixty-Seven and Fifty Paise Only".
    - Above 99 crore, recurse ("One Hundred Twenty Crore"), which is the usual Indian invoice convention (**convention UNVERIFIED**).
  - **Gujarati and Hindi:** 1–99 are irregular words in both languages, so use **100-entry lookup tables** plus સો/हज़ार/લાખ/लाख/કરોડ/करोड़. The tables need review by a native speaker.
  - Use num2words `en_IN` only as a test oracle for the English integer part if convenient.

---

### 4. Search for mixed Gujarati, Hindi and English with pg_trgm

#### How pg_trgm decides word characters (traced through PG master source, checked 2026-12-20)

- pg_trgm ignores non-word characters. Each word is padded with two leading spaces and one trailing space. Multibyte trigrams are stored as a 3-byte CRC hash, and `show_trgm` prints them as hex. GIN and GiST `*_trgm_ops` speed up `LIKE`/`ILIKE` (not left-anchored), regex and similarity. A pattern with no extractable trigrams falls back to a full index scan. [pg_trgm docs](https://www.postgresql.org/docs/current/pgtrgm.html), [`trgm_op.c`](https://raw.githubusercontent.com/postgres/postgres/master/contrib/pg_trgm/trgm_op.c).
- `ISWORDCHR` → `t_isalnum_with_len` → `pg_isw*alnum(..., pg_database_locale())`. So it depends on the **database's default locale provider** ([`trgm.h`](https://raw.githubusercontent.com/postgres/postgres/master/contrib/pg_trgm/trgm.h), [`ts_locale.c`](https://raw.githubusercontent.com/postgres/postgres/master/src/backend/tsearch/ts_locale.c)).
  - **builtin** provider: `pg_u_isalnum` uses the Unicode **Alphabetic** property ([`pg_locale_builtin.c`](https://raw.githubusercontent.com/postgres/postgres/master/src/backend/utils/adt/pg_locale_builtin.c), [`unicode_category.c`](https://raw.githubusercontent.com/postgres/postgres/master/src/common/unicode_category.c)).
  - **libc/glibc:** `iswalnum` with glibc's alpha class, which is generated from Unicode Alphabetic plus non-ASCII digits ([glibc `unicode_utils.py`](https://raw.githubusercontent.com/bminor/glibc/master/localedata/unicode-gen/unicode_utils.py)). So it behaves about the same as builtin.
  - **ICU** provider: `u_isalnum`, which is true only for general category **L or Nd** ([`pg_locale_icu.c`](https://raw.githubusercontent.com/postgres/postgres/master/src/backend/utils/adt/pg_locale_icu.c), [ICU uchar.h docs](https://unicode-org.github.io/icu-docs/apidoc/released/icu4c/uchar_8h.html)).
- **Effect on Indic text:**
  - In Devanagari and Gujarati, the **virama/halant (U+094D, U+0ACD) and nukta (U+093C, U+0ABC) are *not* Alphabetic**. Neither are danda (U+0964/5) or the Gujarati rupee sign (U+0AF1). [Unicode set query](https://util.unicode.org/UnicodeJsps/list-unicodeset.jsp?a=%5B%5B%5Cu0900-%5Cu097F%5Cu0A80-%5Cu0AFF%5D-%5B%3AAlphabetic%3A%5D-%5B%3ANd%3A%5D%5D&g=&i=), checked 2026-12-20.
  - Vowel signs (matras) and anusvara **are** Alphabetic (Other_Alphabetic).
  - With **builtin or glibc**, words split at every virama and nukta. For example, "સ્ટીલ" splits into "સ" + "ટીલ", and conjuncts such as ક્ષ and श्र are broken. Matching still works because both sides split the same way, but short fragments give noisy similarity scores.
  - With an **ICU-provider database**, matras (category Mc/Mn) are **not** alnum on PG master. Words fragment at nearly every syllable, and trigram similarity becomes close to useless for Indic text.
  - **UNVERIFIED**: the exact behaviour on PG 15–17 with ICU databases (the code paths were refactored in PG 18).
  - A `C`/POSIX (non-UTF-8 ctype) database would treat all non-ASCII as non-word (**UNVERIFIED for the PG 17+ builtin C locale**). Avoid it.
- **Correctness note:** `ILIKE '%term%'` with a trigram GIN index still returns correct results even when word splitting is poor, because the index only finds candidates and the heap recheck uses the real `LIKE`. Only speed and the similarity operators (`%`, `similarity`, `word_similarity`) degrade.

#### Sorting

- Use ICU collations for display order:
  - `CREATE COLLATION gu_in (provider = icu, locale = 'gu-IN');`
  - Or use the predefined `"gu-x-icu"` / `"hi-x-icu"` collations if the server was built with ICU.
- In Django, use `order_by(Collate("name", "gu-x-icu"))` or `db_collation` on the field.
- Keep the **database default** on builtin (`C.UTF-8`, PG 17+) or a libc UTF-8 locale.
- Don't use nondeterministic collations on searched columns (`LIKE` support for them is limited).

#### Recommended setup

1. Create the DB with UTF-8 encoding and default provider **builtin `C.UTF-8`** (or libc `en_US.UTF-8` / `C.UTF-8`), **not ICU**. On a managed host, check with `SELECT datlocprovider, datcollate, datctype FROM pg_database WHERE datname = current_database();`.
2. `CREATE EXTENSION pg_trgm;` (and optionally `btree_gin`) in a migration (`TrigramExtension`).
3. Store a `search_text` column per searchable model, computed in Python on save:
   - apply `unicodedata.normalize("NFC")` and `casefold()`
   - **remove virama, nukta, ZWJ and ZWNJ (U+200C/U+200D)**
   - collapse whitespace
   - concatenate name, phone digits, GSTIN, SKU and so on
   Apply the same function to the query. The column is then searched with an index `GinIndex(fields=["search_text"], opclasses=["gin_trgm_ops"])`. Filter `business_id` first. A composite `btree_gin` index (business, search_text) is an optional later optimization.
4. Query with `search_text__icontains=q` for recall and order by `TrigramWordSimilarity(q, "search_text")`. Short queries (1–2 characters) do prefix or `icontains` only.
5. **Acceptance test on the real server**, run in a migration test or a smoke script:
   - `SELECT show_trgm('સ્ટીલ ભંડાર'), show_trgm('श्रीराम ट्रेडर्स');`
   - similarity checks between spelling variants
   - record the provider and version in the README
6. Later (not v1): add a Latin transliteration of Gujarati and Hindi names into `search_text`, so "ramesh" finds "રમેશ". This needs a transliteration library (**not evaluated**).
7. `unaccent` is irrelevant for Indic scripts. It's only useful for Latin accents and can be skipped in v1.

---

### 5. Concurrency for the inventory ledger, documents and double submits

Primary references (checked 2026-12-20):
- [Django `select_for_update`](https://docs.djangoproject.com/en/6.1/ref/models/querysets/#select-for-update)
- [PostgreSQL explicit locking and deadlocks](https://www.postgresql.org/docs/current/explicit-locking.html)
- [Brandur Leach, Implementing Stripe-like Idempotency Keys in Postgres (2017)](https://brandur.org/idempotency-keys)
- [Cybertec on gapless sequences](https://cybertec-postgresql.com/en/?p=41348) and the [pgsql-general thread on gap-less sequences](https://www.postgresql.org/message-id/legacy/pgsql-general/2006-08/msg00744.php)

Key facts from the docs:
- `select_for_update()` locks when the queryset is **evaluated**. It raises `TransactionManagementError` in autocommit.
- It locks `select_related` rows too unless you pass `of=("self",)`.
- `nowait` / `skip_locked` are mutually exclusive. `no_key=True` takes the weaker `FOR NO KEY UPDATE`, which lets FK inserts that reference the locked row proceed.
- `TestCase` hides missing-transaction bugs. Use `TransactionTestCase` for locking tests.
- PG's advice: "acquire locks on multiple objects in a consistent order". Take the most restrictive lock first, retry on deadlock, and never hold transactions open while waiting for user input.

#### Pattern

- **Ledger model:**
  - Use an append-only `StockMovement(business, item, location, qty_delta, doc_type, doc_id, created_at, created_by)`.
  - `StockLevel(business, item, location, qty)` is a derived cache, unique on `(business, item, location)`.
  - Add a `CheckConstraint(qty >= 0)` if negative stock is disallowed per business. It must be conditional if that's a setting, or enforced in the service layer.
  - Each document post runs in **one** `transaction.atomic()`:
    1. Ensure StockLevel rows exist (`bulk_create(..., ignore_conflicts=True)` = `INSERT ... ON CONFLICT DO NOTHING`).
    2. Lock them in a **deterministic order**: `StockLevel.objects.select_for_update(of=("self",), no_key=True).filter(...).order_by("item_id", "location_id")`, then evaluate with `list()`.
    3. Validate availability, insert movements, and update levels with `F("qty") + delta`.
    4. Allocate the document number **last**, so the hot sequence row is held for the shortest time.
- **Single-row fast path:** a conditional `UPDATE ... SET qty = qty - n WHERE id = ... AND qty >= n` (`filter(...).update(qty=F("qty") - n)` and check the rowcount) needs no explicit lock.
- **Deadlock and serialization retry:** wrap the service call in a decorator that retries up to 3 times on `OperationalError` with SQLSTATE `40P01` (deadlock) or `40001`, with small jitter. A deadlock is detected and aborted by PostgreSQL. It's not silent.
- **Document numbers per financial year:**
  - Use `DocumentSequence(business, doc_type, fy_start_year, prefix, next_value)`, unique on `(business, doc_type, fy_start_year)`.
  - In the posting transaction, run `select_for_update()` on that row, read the value and increment it. Because it's the same transaction as the invoice insert, a rollback leaves **no gap**.
  - The cost is that concurrent invoices for one business serialize on that row. That's fine at small-business volume.
  - Don't use PostgreSQL `SEQUENCE`s for invoice numbers, because they leave gaps on rollback.
  - Indian FY runs 1 Apr–31 Mar. Compute it in `Asia/Kolkata`, not UTC.
  - Add `UniqueConstraint(business, doc_type, fy, number)` as a backstop.
  - GST rules on invoice number format (≤16 characters, unique per FY) belong to the GST research stream (**UNVERIFIED here**).
- **Double-submit idempotency:**
  - Render a hidden `idempotency_key` (uuid4) in each create form at GET time.
  - Create an `IdempotencyKey(business, key, user, request_hash, result_type, result_id, created_at)` row with a unique `(business, key)`. Insert it **in the same transaction** as the document.
  - On `IntegrityError`, reload the existing key and redirect to its result (or show "already submitted").
  - Add Post/Redirect/Get and disable the submit button in JS. These are UX only; the DB constraint is the guarantee.
  - Delete keys older than about 7 days with a periodic job. Brandur suggests a 24–72 h horizon for APIs, but forms can sit in an open tab longer.
- **Testing:** use `TransactionTestCase` with two threads, each on its own connection, posting sales of the last unit. Assert one succeeds and stock never goes negative. Write a similar test for sequence numbers (N parallel posts give 1..N with no duplicates).

---

### 6. Public IDs

- **Python 3.14** has `uuid.uuid7()` (also `uuid6`, `uuid8`). [Python docs](https://docs.python.org/3.14/library/uuid.html), checked 2026-12-20.
  - It uses a 48-bit ms timestamp and a 42-bit counter (monotonic within a millisecond), seeded from `os.urandom` each new millisecond, plus a **32-bit random tail** ([CPython `Lib/uuid.py`](https://raw.githubusercontent.com/python/cpython/3.14/Lib/uuid.py)).
  - So it's not as unguessable as uuid4 (122 random bits).
  - Verified locally: `uuid.uuid7()` works on the installed Python 3.14.6.
- **Django 6.1** adds the `UUID4()` and `UUID7()` DB functions. `UUID7` needs **PostgreSQL 18+** (MariaDB 11.7+, or SQLite on Python 3.14+). [Django 6.1 DB functions](https://docs.djangoproject.com/en/6.1/ref/models/database-functions/).
  - **UNVERIFIED**: the docs show no `db_default=UUID7()` example. Expressions are generally allowed in `db_default`, but this hasn't been tested.
  - A Python-side `default=uuid.uuid7` works on any PostgreSQL version.
- **PostgreSQL 18+** provides `uuidv7()`, `uuidv4()` and `uuid_extract_timestamp()`. [PG UUID functions](https://www.postgresql.org/docs/current/functions-uuid.html).
- **Index implications:**
  - Random v4 keys insert at random B-tree leaf positions. That means more page splits, more WAL and a worse cache hit rate.
  - v7 and bigint insert at the right edge of the index.
  - A UUID takes 16 bytes versus 8 for bigint, in every FK and index.
  - At our scale (millions of rows at most) neither cost is noticeable. v7 is free locality, so prefer it. (General knowledge; no benchmark fetched.)
- **Leak:** v7 exposes the creation time to the millisecond, and `uuid_extract_timestamp` reads it. That's acceptable for authenticated, tenant-scoped URLs. Business-sensitive timing is already visible on the document.

#### Recommendation

- Keep Django's default **`BigAutoField` PK** internally, for joins and FKs.
- Add `public_id = UUIDField(default=uuid.uuid7, unique=True, editable=False)` to user-facing models and use it in URLs: `/b/<business_public_id>/invoices/<public_id>/`.
- Authorization comes from the tenant scope and membership checks, never from ID secrecy.
- **Unauthenticated share links** (for example an invoice PDF link sent on WhatsApp) use a separate revocable `share_token = secrets.token_urlsafe(16)` (128 bits) with an expiry, not the UUID.
- Skip custom short-ID schemes in v1. If URL length matters later, base32-encode the UUID (26 characters) at the URL layer without changing storage.

---

## Part C. Hosting, ops services, GST, GSTIN, DPDP, SMS

Prepared 2026-12-20 for a Django web app for small Indian businesses (stock, purchase orders to suppliers, team tasks). Operator: a solo student, based in Gujarat.

Conventions:
- Every section says when it was checked. Prices are in USD unless marked otherwise.
- **UNVERIFIED** marks a claim I could not confirm from a primary or official source during this session.
- FX used for INR conversions: **1 USD ≈ ₹92**. Mid-December 2026 market rate was about ₹92.2–92.9 per USD ([investingcube](https://www.investingcube.com/cryptocurrency/usd-inr-forecast-rupee-pulls-back-from-96-78-peak-to-92-15/)). This is not an official RBI reference rate.
- Sections 3–6 are not legal or tax advice. Have a CA or lawyer validate them before launch.

---

### 1. Render (render.com): pricing and features

*Checked 2026-12-20.* Sources: [render.com/pricing](https://render.com/pricing), [docs/compute-plans-update](https://render.com/docs/compute-plans-update), [docs/new-workspace-plans](https://render.com/docs/new-workspace-plans), [changelog: updated workspace plans (Apr 23 2026)](https://render.com/changelog/updated-plans-for-render-workspaces), [docs/regions](https://render.com/docs/regions), [docs/free](https://render.com/docs/free), [docs/deploys](https://render.com/docs/deploys), [docs/health-checks](https://render.com/docs/health-checks), [docs/postgresql-backups](https://render.com/docs/postgresql-backups), [docs/postgresql-creating-connecting](https://render.com/docs/postgresql-creating-connecting), [docs/cronjobs](https://render.com/docs/cronjobs)

#### 1.1 Naming changes in 2026 (important when reading older guides)
- **Workspace plans** are now **Hobby / Pro / Scale / Enterprise**. They replaced the legacy Hobby / Professional / Organization plans, which were announced on 23 Apr 2026. Legacy workspaces were migrated automatically by 1 Aug 2026. Seat fees were removed.
- **Compute plans got new IDs on 26 Aug 2026.** The legacy names still work in Blueprints and the API, with the same specs and prices:
  - `starter` → `0.5c-512mb`
  - `standard` → `1c-2g`
  - `pro` → `2c-4g`
- Postgres plans now use the same CPU/RAM IDs, such as `0.1c-256mb` and `0.5c-1g`. Storage is priced separately. The docs I read did not give an explicit mapping from the legacy `basic-256mb` / `basic-1gb` names. My assumption that they correspond to `0.1c-256mb` / `0.5c-1g` is **UNVERIFIED**.

#### 1.2 Web services (per instance, per month, billed per second)
| Plan ID (legacy name) | CPU | RAM | USD/mo |
|---|---|---|---|
| free | shared | 512 MB | $0 (spins down after 15 min idle; 750 free instance-hours/workspace/month) |
| `0.5c-512mb` (Starter) | <1 | 512 MB | **$7** |
| `1c-2g` (Standard) | 1 | 2 GB | **$25** |
| `2c-4g` (Pro) | 2 | 4 GB | $85 |

- SSD disks for services cost $0.25/GB/month. Attaching a persistent disk **disables zero-downtime deploys**, so avoid disks and put user files in R2 instead.
- **Docker deploys:** supported. Render either builds from your Dockerfile or pulls a prebuilt image from a registry. You cannot set a build command for Docker services. The Dockerfile `CMD` runs by default, and you can override it with "Docker Command".
- **Pre-deploy command:** runs after the build and before the new version goes live, on a separate instance with no access to the service's disk. It is intended for tasks like `python manage.py migrate`. Timeout is 30 min, and it uses pipeline minutes. It is **available for paid web services, private services and background workers only**, so a free staging web service has no pre-deploy step and needs migrations in its start command.
- **Zero-downtime deploys:** the new instance starts while the old one keeps serving. Traffic switches once the new instance is healthy. The old instance gets SIGTERM after 60 s, then SIGKILL after a 30 s default shutdown delay. A failed build leaves the old version running.
- **Health checks:**
  - The default is a TCP check. You can configure an HTTP path in the dashboard or with `healthCheckPath` in `render.yaml`.
  - 2xx or 3xx within 5 s counts as healthy.
  - During a deploy, new instances must pass within 15 min or the deploy is cancelled.
  - On a running service, Render stops routing to an instance after 15 s of consecutive failures and restarts it after 60 s.
  - The docs list no plan restriction.
- **Instant rollbacks** keep 5 builds on Hobby and 15 on Pro.

#### 1.3 Managed Postgres ("flexible" plans: instance + storage billed separately)
| Plan ID | CPU | RAM | Conns | USD/mo |
|---|---|---|---|---|
| free | – | 256 MB | 100 | $0. **Expires 30 days after creation**, then a 14-day grace period to upgrade before deletion. Only 1 free DB per workspace. No backups or PITR. |
| `0.1c-256mb` | <1 | 256 MB | 100 | **$6** |
| `0.5c-1g` | <1 | 1 GB | 100 | **$19** |
| `1c-2g` | 1 | 2 GB | 100 | $40 |
| `1c-4g` | 1 | 4 GB | 100 | $55 |

- **Storage costs $0.30/GB/month.** You can start at 1 GB or any multiple of 5 GB. Storage can only be increased, never reduced. Optional autoscaling adds about 50% when the disk is 90% full.
- **Backups and PITR** apply to paid instances only. Free-plan databases get no recovery capabilities and no logical backups.
  - **Hobby workspace:** restore to any point in the **last 3 days**.
  - **Pro and higher:** **last 7 days**. Upgrading does not backfill history.
  - You cannot restore to within the last 10 minutes. Each restore creates a new instance.
  - **Logical backups (exports):** on-demand `.dir.tar.gz` exports, kept 7 days on every workspace plan.
  - Recommendation: also run our own nightly `pg_dump` to R2 from the cron job. That gives a backup Render cannot lose and a longer retention than 3 days.

#### 1.4 Cron jobs
- Billed per second of run time. The smallest plan, `0.5c-512mb`, costs **$0.00016/min**.
- **Minimum charge: $1/month per cron job service.**
- Maximum run time is 12 h.
- A daily job of a few minutes therefore costs **$1/month**, the minimum.

#### 1.5 Workspace plans: is a paid one needed?
| | Hobby | Pro |
|---|---|---|
| Fee | **$0** + compute | **$25/mo** + compute |
| Members | **1** | unlimited |
| Included bandwidth | **5 GB/mo** (then $0.15/GB) | 25 GB/mo |
| PITR window | 3 days | 7 days |
| Log retention | 7 days | 14 days |
| Build minutes | 500/mo | 1,000/mo |
| Services / environments | max 25 services; 2 environments per project | unlimited |
| Preview envs | single-service only | full-stack |
| Custom domains | 2 | 15 |
| Autoscaling | no | yes |

**Verdict: Hobby is sufficient.** Docker, pre-deploy, health checks, zero-downtime deploys, PITR (3 days) and cron jobs all work on Hobby. Two environments per project covers staging plus production.

Reasons to upgrade to Pro ($25) later:
- a second team member
- 7-day PITR
- more than 5 GB/month of egress, if static and media files are not offloaded to R2 or a CDN
- more than 2 custom domains

#### 1.6 Regions and latency
- Render regions: **Oregon, Ohio, Virginia, Frankfurt, Singapore. There is no India region.**
- **Singapore is the nearest to Gujarat.**
- Measured RTT figures:
  - Singapore to Mumbai: about 58 ms in a RIPE Atlas-based test ([space-node](https://space-node.net/blog/singapore-ping-southeast-asia-measured-2026)).
  - AWS ap-south-1 to ap-southeast-1: about 63 ms ([economize](https://www.economize.cloud/resources/aws/latency/ap-south-1-vs-ap-southeast-1/)).
- **Estimate for Gujarat users to Render Singapore: about 60–90 ms RTT.** Most Gujarat traffic exits via Mumbai, and last-mile mobile adds more. This is fine for a server-rendered Django app. **UNVERIFIED**: I could not find a published Ahmedabad/Surat-to-Singapore measurement.
- Keep the web service and Postgres in the **same region** (Singapore). Cross-region DB latency would dominate.

#### 1.7 Monthly cost estimate (Render, Singapore, Hobby workspace)
| Line | A. Minimal | B. Recommended | C. Comfortable |
|---|---|---|---|
| Prod web | Starter `0.5c-512mb` $7 | Starter $7 | Standard `1c-2g` $25 |
| Prod Postgres | `0.1c-256mb` $6 + 5 GB × $0.30 = $7.50 | `0.5c-1g` $19 + 5 GB = $20.50 | `0.5c-1g` $19 + 10 GB = $22 |
| Prod cron (1 job) | $1 (minimum) | $1 | $1 |
| Staging web | Free $0 (sleeps; no pre-deploy) | Starter $7 | Starter $7 |
| Staging Postgres | Free $0 (**expires every 30 days**) | `0.1c-256mb` $6 + 1 GB = $6.30 | $6.30 |
| Workspace | Hobby $0 | Hobby $0 | Hobby $0 |
| **Total USD/mo** | **$15.50** | **$41.80** | **$61.30** |
| **≈ INR/mo (₹92/$)** | **≈ ₹1,430** | **≈ ₹3,850** | **≈ ₹5,640** |

Notes on the estimate:
- **Recommended: B (about $42 ≈ ₹3,850/month).** 256 MB of RAM for Postgres is tight for a multi-tenant Django app, so prod uses 1 GB.
- For staging, the free DB has to be recreated every 30 days. Option A avoids the cost, but you pay for it in hassle.
- Not included:
  - bandwidth overage beyond 5 GB at $0.15/GB
  - possible **18% GST** that Render may add for Indian customers, or bank forex markup (about 2–3.5%) on a USD card charge. Both are **UNVERIFIED** for Render.
  - add-on services: R2, Sentry and email should stay $0 at launch (section 2).
- With Pro added later: +$25/month.

#### 1.8 Alternatives (brief)
| Option | Price snapshot | Trade-offs for a solo student |
|---|---|---|
| **Railway** ([pricing](https://railway.com/pricing), [regions](https://docs.railway.com/reference/deployment-regions)) | Hobby $5/mo incl. $5 usage; usage ≈ $10/GB-RAM-mo, $20/vCPU-mo, volumes $0.15/GB-mo, egress $0.05/GB | **Singapore region exists**; no India region. Very good developer experience. Usage-based billing is less predictable. Postgres runs as a container with a volume; how managed backups and PITR compare to Render is **UNVERIFIED**. |
| **Fly.io** ([pricing](https://docs.fly.io/about/pricing), [regions](https://docs.fly.io/reference/regions)) | shared-cpu-1x 1 GB: $6.70 (iad) / **$8.50 in `sin`**; Managed Postgres "Developer" $4/mo (≤5 GB, 20 conns, pauses when idle) | **No Mumbai region** in the current list; Singapore is available. More ops knowledge needed (machines, volumes, flyctl). Egress from India-priced regions is $0.12/GB. |
| **DigitalOcean BLR1 (Bangalore)** ([droplets](https://www.digitalocean.com/pricing/droplets)) | Basic droplet $6 (1 GB) / $12 (2 GB); managed Postgres from about $15/mo (**UNVERIFIED**) | **In-India latency (roughly 20–40 ms from Gujarat, an estimate)**. With a plain VPS you own OS patching, TLS, backups, zero-downtime deploys and monitoring. That is a lot for a solo student. |
| **AWS Lightsail Mumbai** ([pricing](https://aws.amazon.com/lightsail/pricing/)) | $7 (1 GB, IPv4) / $12 (2 GB); managed DB $15 (1 GB) / $30 (2 GB) | Mumbai region with fixed pricing, but **Mumbai bundles get half the data-transfer allowance**. Still a VPS, so the ops burden is similar to DigitalOcean. |
| **Hetzner Cloud** ([cloud](https://www.hetzner.com/cloud/)) | from €5.49/mo | Cheapest raw compute. **No India location**; Singapore exists. Singapore traffic allowance and pricing differences are **UNVERIFIED**. Full self-ops. |

**Takeaway:** stay on Render Singapore for its managed deploys, PITR and health checks. Revisit DigitalOcean BLR1 or Lightsail Mumbai only if latency or data-residency becomes a customer requirement. The DPDP Act has no general localisation requirement (section 6).

---

### 2. Storage, monitoring and email services

*Checked 2026-12-20.*

#### 2.1 Cloudflare R2
Sources: [R2 pricing](https://developers.cloudflare.com/r2/pricing/), [presigned URLs](https://developers.cloudflare.com/r2/api/s3/presigned-urls/), [boto3 example](https://developers.cloudflare.com/r2/examples/aws/boto3/), [django-storages R2 page](https://django-storages.readthedocs.io/en/latest/backends/s3_compatible/cloudflare-r2.html)

- **Free tier (per month, Standard storage):**
  - **10 GB-month** storage
  - **1 million Class A** operations (writes, lists)
  - **10 million Class B** operations (reads)
  - **Egress is free**
- **Paid rates:**
  - Storage $0.0185/GB-month. Pay-as-you-go subscriptions that started before 1 Jan 2027 keep $0.015 until 15 Mar 2027.
  - Class A $4.50 per million.
  - Class B $0.36 per million.
- **django-storages setup:** use the S3 backend with these settings:
  - `endpoint_url = https://<ACCOUNT_ID>.r2.cloudflarestorage.com`
  - `access_key` / `secret_key` from an R2 API token
  - `bucket_name`
  - Cloudflare's own boto3 example uses `region_name="auto"`.
  - Use a custom domain for public static assets.
  - Recent boto3 versions send new default integrity checksums. If uploads fail, set `AWS_REQUEST_CHECKSUM_CALCULATION=when_required` / `AWS_RESPONSE_CHECKSUM_VALIDATION=when_required`. **UNVERIFIED**: I did not see this in Cloudflare's docs during this check; it is a known community workaround.
- **Presigned URLs:**
  - Supported methods are **GET, HEAD, PUT, DELETE**. **POST is not supported**, so HTML form-POST uploads do not work. Use presigned PUT from JS, or upload through Django.
  - Signing is SigV4. Expiry ranges from 1 s to **7 days**.
  - Presigned URLs **only work on the S3 API domain**, not custom domains.
  - Configure bucket CORS for browser PUTs. If you sign `Content-Type`, the client must send the same header or R2 returns 403.
  - Recommendation: keep invoices and attachments private (`querystring_auth=True`) and serve them through short-lived presigned GETs.

#### 2.2 Sentry ([pricing](https://sentry.io/pricing/))
- **Developer (free) plan:**
  - 1 user
  - **5,000 errors/month**
  - 5M spans
  - 50 session replays
  - 1 cron monitor
  - 1 uptime monitor
  - 1 GB attachments
  - **30-day** lookback
- Team plan: $29/mo, or $26/mo billed annually.
- The free plan is enough for launch. Use the free cron monitor for the nightly job.

#### 2.3 Uptime monitoring
- **UptimeRobot Free** ([pricing](https://uptimerobot.com/pricing/)):
  - **50 monitors at a 5-minute interval**
  - 1 basic status page
  - email alerts, with SMS and voice needing purchased credits
  - The page currently says it is fine "for personal and commercial projects".
  - The cheapest paid plan, Solo, costs $10/mo ($9 billed annually).
- **Better Stack Free** ([pricing](https://betterstack.com/pricing)):
  - 10 monitors/heartbeats
  - 1 status page
  - Slack and email alerts
  - It is described as "for personal projects", so business use may need a paid plan.
  - The free check interval is **UNVERIFIED**.
- **Pick: UptimeRobot Free** monitoring `/healthz` on prod, plus Sentry's 1 free uptime monitor as a second opinion.

#### 2.4 Transactional email (usable from India)
| Provider | Free tier | Cheapest paid | Notes |
|---|---|---|---|
| **Amazon SES** ([pricing](https://aws.amazon.com/ses/pricing/), [endpoints](https://docs.aws.amazon.com/general/latest/gr/ses.html)) | No permanent free email quota is listed now; new AWS accounts get up to $200 in Free Tier credits (6-month free plan) | **$0.10 per 1,000 emails**, plus $0.12/GB of attachments | Has a **Mumbai region (ap-south-1)** with API and SMTP endpoints. The pricing page shows no region-specific SES price; that rates are uniform across regions is **UNVERIFIED**. New accounts start in the sandbox and must request production access. Cheapest at scale, with the most setup work (DKIM, SPF, bounce handling). |
| **Brevo** ([help: free plan limits](https://help.brevo.com/hc/en-us/articles/208580669)) | **300 emails/day**, transactional included; free plan adds a "Sent with Brevo" sticker | Starter from about $9/mo (**UNVERIFIED**; the pricing page did not render) | Easy SMTP. Has an Indian customer base. |
| **Resend** ([pricing](https://resend.com/pricing)) | **3,000/month, 100/day**, 3 domains | Pro $20/mo for 50,000 | Best developer experience. Sending regions are configurable; whether an Asia region exists is **UNVERIFIED**. |
| **Postmark** ([pricing](https://postmarkapp.com/pricing)) | 100/month (developer) | Basic $15/mo for 10,000 | Excellent deliverability. The free tier is too small for production. |

**Pick for launch:** Brevo free (300/day) or Resend free (100/day) through `django-anymail`, which makes switching to SES later a settings change.

---

### 3. GST rate structure after "GST 2.0" (effective 22 Sep 2025)

*Checked 2026-12-20.*

Sources:
- [PIB release on the CBIC rate notifications, PRID 2168426](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2168426). It returned 403 to my fetcher, so I relied on summaries of it.
- [EY alert on the CBIC notifications of 17 Sep 2025](https://www.ey.com/en_in/technical/alerts-hub/2025/09/cbic-issues-notifications-giving-effect-to-the-recommendations-made)
- [taxguru summary of Notification 9/2025-CT(Rate)](https://taxguru.in/goods-and-service-tax/summary-cgst-rate-notification-issued-post-56th-council-meeting.html)
- [CA Club: notification 9/2025 text](https://www.caclubindia.com/notice_circulars/notification-no-9-2025-central-tax-rate-dated-17th-september-2025-revised-gst-rates-on-intra-state-supply-of-goods-11493.asp)
- [WB Commercial Taxes presentation on the 56th GST Council](https://comtax.wb.gov.in/GST/GST_PPU/Presentation_Recent%20Changes%5B56th%20GSTCM%5D.pdf)
- [LiveLaw on the tobacco changes of 1 Feb 2026](https://www.livelaw.in/tax-cases/new-rsp-based-valuation-mechanism-40-gst-rate-on-pan-masala-cigarettes-cigars-tobacco-products-from-february-01-516688)
- [Business Today on the tobacco regime from 1 Feb 2026](https://www.businesstoday.in/amp/personal-finance/tax/story/tobacco-tax-regime-from-february-1-excise-duty-health-cess-replace-gst-compensation-levy-513811-2026-01-31)

**Caveat:** I could not open the CBIC or GST Council PDFs directly (403 or certificate errors). The facts below come from multiple consistent secondary sources that quote the notifications. Re-verify against [cbic-gst.gov.in](https://cbic-gst.gov.in/central-tax-rate-notifications.html) / [gstcouncil.gov.in](https://gstcouncil.gov.in/cgst-rate-notification) before go-live.

#### 3.1 What changed
- **56th GST Council (3 Sep 2025).** CBIC issued Notifications **9/2025 to 17/2025-Central Tax (Rate)**, with matching IGST/UTGST notifications, all dated 17 Sep 2025 and **effective 22 Sep 2025**.
- **Notification 9/2025-CT(Rate)** supersedes 1/2017-CT(Rate) for goods. It has **7 schedules** with these CGST rates (the intra-state total is double):

  | Schedule | CGST | Total (CGST+SGST) = IGST |
  |---|---|---|
  | I | 2.5% | **5%** (merit rate) |
  | II | 9% | **18%** (standard rate) |
  | III | 20% | **40%** (demerit rate: luxury/sin) |
  | IV | 1.5% | **3%** (gold, silver, precious metals, jewellery) |
  | V | 0.125% | **0.25%** (rough precious/semi-precious stones, rough diamonds) |
  | VI | 0.75% | **1.5%** (cut and polished diamonds; see note) |
  | VII | 14% | **28%** (residual: tobacco/pan masala, kept at 28% + cess until the cess was retired) |

- **The 12% and 28% slabs were removed for general goods.** Most 12% items moved to 5%, and most 28% items moved to 18%. Luxury and sin goods moved to 40%.
- **Compensation cess:**
  - **2/2025-Compensation Cess (Rate)** cut cess to **nil** from 22 Sep 2025 on most goods, such as motor vehicles and caffeinated beverages, with the cess folded into the 40% rate.
  - Tobacco and pan masala stayed at 28% + cess until the cess-backed loans were settled.
  - **From 1 Feb 2026, 3/2025-Compensation Cess (Rate) set cess to NIL on tobacco and pan masala as well.** Those goods moved to **40% GST** (bidis to 18%) under notification 19/2025-CT(Rate), with RSP-based valuation (20/2025-CT).
  - On top of that came a new additional central excise duty on tobacco and a Health and National Security Cess on pan masala. These are outside GST.
  - **So as of Dec 2026, compensation cess is effectively gone.** Whether Schedule VII (28%) was formally omitted or still holds any entry is **UNVERIFIED**. Treat 28% as legacy.
- **Note on 1.5%:** cut and polished diamonds went from 0.25% to **1.5%** after the 47th Council, effective 18 Jul 2022 ([GJEPC](https://gjepc.org/solitaire/?p=16021)). That Schedule VI of 9/2025 still covers exactly these goods is **UNVERIFIED**.
- **0.1% (merchant exporters):** supplies to registered merchant exporters at **0.1% IGST** (Notif. 41/2017-IT(Rate)), or 0.05% CGST + 0.05% SGST (Notif. 40/2017-CT(Rate)), subject to conditions ([gstcouncil node 4463](https://gstcouncil.gov.in/node/4463)). That these remain in force after GST 2.0 is **UNVERIFIED**, though I found no rescission.
- **Notification 9/2025 itself was amended** for Finance Act 2026 tariff-entry changes from 1 May 2026, per CA Club. Rates per HSN can change, so make the rate master data-driven with effective dates.
- **Services** use separate notifications (15/2025-CT(Rate) amends 11/2017). Some service rates that are not goods slabs still exist, such as 1% and 7.5% for certain real estate. These are out of scope for PO goods.

#### 3.2 Seed list for a `GstRate` table
Suggested fields: `code`, `rate_percent` (Decimal 6,3), `cgst`, `sgst_utgst`, `igst`, `description`, `valid_from`, `valid_to`, `is_active`.

`cgst` = `sgst_utgst` = `rate/2`, and `igst` = `rate`.

| code | rate % | CGST % | SGST/UTGST % | IGST % | description | valid_from | valid_to | active |
|---|---|---|---|---|---|---|---|---|
| NIL | 0 | 0 | 0 | 0 | Nil-rated goods (fresh produce, essentials, items moved to 0% in GST 2.0) | 2017-07-01 | – | yes |
| EXEMPT | 0 | 0 | 0 | 0 | Exempt supply (exemption notification). Keep separate from NIL for returns. | 2017-07-01 | – | yes |
| NONGST | 0 | 0 | 0 | 0 | Non-GST supply (e.g. petrol, diesel, alcohol for human consumption) | 2017-07-01 | – | yes |
| GST0_1 | 0.1 | 0.05 | 0.05 | 0.1 | Supply to merchant exporter (Notif. 40/2017-CT(R), 41/2017-IT(R)); conditional | 2017-10-23 | – | yes (**UNVERIFIED** still in force) |
| GST0_25 | 0.25 | 0.125 | 0.125 | 0.25 | Rough precious and semi-precious stones, rough diamonds (Sch. V) | 2017-07-01 | – | yes |
| GST1_5 | 1.5 | 0.75 | 0.75 | 1.5 | Cut and polished diamonds (Sch. VI) | 2022-07-18 | – | yes |
| GST3 | 3 | 1.5 | 1.5 | 3 | Gold, silver, platinum, precious-metal articles and jewellery (Sch. IV) | 2017-07-01 | – | yes |
| GST5 | 5 | 2.5 | 2.5 | 5 | Merit rate (Sch. I): many food items, medicines, agri inputs, many former-12% goods | 2017-07-01 | – | yes |
| GST18 | 18 | 9 | 9 | 18 | Standard rate (Sch. II): most goods, including most former-28% goods (e.g. cement, ACs, small cars) | 2017-07-01 | – | yes |
| GST40 | 40 | 20 | 20 | 40 | Demerit rate (Sch. III): aerated, caffeinated and carbonated beverages; cars above small-car limits; motorcycles >350cc; yachts; personal aircraft; and, from 2026-02-01, tobacco and pan masala | 2025-09-22 | – | yes |
| GST12 | 12 | 6 | 6 | 12 | **Legacy.** Slab removed by GST 2.0. Keep for historical POs only. | 2017-07-01 | 2025-09-21 | no |
| GST28 | 28 | 14 | 14 | 28 | **Legacy.** Removed for general goods on 2025-09-22. Tobacco and pan masala stayed at 28% (+cess) until 2026-01-31 (Sch. VII). | 2017-07-01 | 2026-01-31 | no |

Design notes:
- Store a **snapshot of the rate on each PO line**, not a foreign-key-only reference, so that historical POs never change.
- Map product to HSN to default rate. Let users override the rate, because the supplier's invoice governs.
- Do **not** model compensation cess for new transactions. If you keep a `cess_percent` column, default it to 0.

---

### 4. CGST+SGST vs IGST on a purchase order (we are the buyer)

*Checked 2026-12-20.*

Sources:
- IGST Act s.10(1)(a), as quoted in [ICAI/ICMAI study material](https://icmai.in/upload/Taxation/Courses/PPT/GST_18_PPT_2206_25_1.pdf) and [LiveLaw on Karnataka HC (Toyota Kirloskar, Dec 2025)](https://www.livelaw.in/high-court/karnataka-high-court/s-101a-igst-place-of-supply-depends-on-where-movement-terminates-not-where-goods-handed-to-carrier-karnataka-hc-quashes-demand-against-toyota-kirloskar-513679)
- [IGST Act s.16 (CBIC tax repository)](https://taxinformation.cbic.gov.in/content/html/tax_repository/gst/acts/2017_IGST_Act/active/chaptervii/section16_v1.00.html)
- [taxguru on SEZ](https://taxguru.in/goods-and-service-tax/gst-applicability-sez-transactions.html)
- [CGST s.170 text (knowyourgst)](https://www.knowyourgst.com/gstlaw/cgst-act/170-rounding-off-of-tax-etc-170/)
- [ClearTax on s.170](https://cleartax.in/s/rounding-off-tax-section-170-gst)
- [Notif. 4/2017-CT(Rate) RCM goods (GST Council)](https://gstcouncil.gov.in/node/4425)
- [UTGST overview (ClearTax)](https://cleartax.in/s/utgst)

#### 4.1 Core rule
1. **Place of supply (POS) for goods involving movement** = *the location of the goods when movement terminates for delivery to the recipient* (IGST s.10(1)(a)). It does not matter who arranges transport. The Karnataka HC (Dec 2025) confirmed that it is where movement *terminates*, not where goods are handed to the carrier.
   - For our PO, POS state = the state of the **delivery (ship-to) address** on the PO.
2. **Location of supplier** = the state of the supplier's registration that issues the invoice, i.e. the **first 2 digits of the supplier GSTIN**.
3. If supplier state == POS state, the supply is **intra-state**: **CGST + SGST** (or **CGST + UTGST** in a UT without a legislature), each at rate ÷ 2.
4. Otherwise it is **inter-state**: **IGST** at the full rate.

Pseudocode:
```
if supplier.is_composition or not supplier.gst_registered: tax = 0 (see edge cases)
elif delivery.is_sez_unit_or_developer:                    IGST (zero-rated under LUT → 0)
elif supplier_state == pos_state:                          CGST + (UTGST if pos_state in UTGST_UTS else SGST)
else:                                                      IGST
```

#### 4.2 Edge cases
- **Unregistered supplier.** The supplier cannot charge GST, so the PO tax is 0. Reverse charge for goods applies **only to notified goods** under s.9(3), via Notif. 4/2017-CT(Rate) as amended.
  - Confirmed examples: cashew nuts (not shelled or peeled) from an agriculturist, and raw cotton.
  - Commonly listed but **UNVERIFIED in this session**: tobacco leaves, bidi wrapper (tendu) leaves, silk yarn, and metal scrap from an unregistered person (added 2024).
  - General RCM on purchases from unregistered persons, s.9(4), applies only to notified classes of registered persons, currently understood as real-estate promoters (**UNVERIFIED**).
  - For the MVP, flag the line "RCM may apply" with a per-HSN override. Do not auto-compute it.
- **Composition-scheme supplier.**
  - It cannot collect tax from the recipient and issues a **bill of supply** (CGST s.10(4), s.31(3)(c)). PO tax is 0, and the buyer gets no ITC.
  - Composition persons also **cannot make inter-state outward supplies of goods** (s.10(2)(c)). The app should warn if the supplier is composition and the supplier state differs from the POS state.
  - Statute references are from my knowledge of the Act. The CBIC page failed to load (certificate error), so these are **UNVERIFIED** this session.
- **Buyer not GST-registered.** A registered supplier still charges GST using the same POS rule (delivery location). The buyer simply cannot claim ITC. The app should still split CGST/SGST vs IGST correctly and mark the tax as cost.
- **Union Territories.** UTGST replaces SGST in UTs **without** a legislature:
  - Chandigarh (04)
  - Dadra & Nagar Haveli and Daman & Diu (26)
  - Lakshadweep (31)
  - Andaman & Nicobar Islands (35)
  - Ladakh (38)

  **Delhi (07), Puducherry (34) and Jammu & Kashmir (01)** have legislatures and use **SGST**. Within one UT the treatment is CGST + UTGST, and between a UT and a state it is IGST.
- **SEZ.** A supply **to** an SEZ unit or developer is treated as **inter-state** (IGST s.7(5)(b)), even within the same state. It is **zero-rated** under s.16(1)(b) for authorised operations: either under LUT with no IGST, or IGST paid and refunded.
  - If *we* are an SEZ unit, the PO should show IGST (or 0 under LUT) regardless of state.
  - A supply **from** an SEZ unit to a domestic-tariff-area buyer is treated like an import (customs duty + IGST through a bill of entry). That is out of MVP scope; **UNVERIFIED** detail.
- **Bill-to / ship-to** (s.10(1)(b)). When goods are delivered to a third party on the buyer's direction, POS = the principal place of business of the person who directed it. Out of MVP scope. Store bill-to and ship-to separately so it can be added later.
- **Buyer with multiple GSTINs.** A PO should be raised from the buyer GSTIN in the delivery state. Otherwise ITC problems follow. This is design guidance only.

#### 4.3 Rounding
- **CGST s.170 (verbatim summary):** tax, interest, penalty, fine or other sums payable, and refunds, are "rounded off to the nearest rupee". 50 paise or more is rounded up to ₹1, and less than 50 paise is ignored.
- Commentary (ClearTax and others) says rounding is applied **per invoice and per tax head**, meaning CGST, SGST and IGST separately. No statute or source prescribes **per-line** rounding.
- In practice, invoices and e-invoices show tax to 2 decimals plus a "Round off" line on the grand total.
- **Recommended implementation:**
  1. Use `Decimal` everywhere.
  2. Per line: `taxable = qty × rate − discount`, then `tax_head = taxable × head_rate`, kept at 2 dp with ROUND_HALF_UP.
  3. Per PO: sum each tax head across lines.
  4. Compute the grand total, then **round to the nearest rupee** with a separate `round_off` amount (|round_off| < ₹1).
  5. Store both the unrounded and rounded figures.
  6. Because the supplier's invoice is what counts, allow a small manual adjustment when matching a PO to a supplier bill.
- Whether the e-invoice/IRP tolerance is ±₹1 is **UNVERIFIED**.

---

### 5. GSTIN format, checksum and state codes

*Checked 2026-12-20.*

Sources:
- [python-stdnum gstin.py (Debian sources)](https://sources.debian.org/data/main/p/python-stdnum/2.2-1/stdnum/in_/gstin.py)
- [Karthikeyan gist with the check-digit algorithm](https://gist.github.com/karthikeyan5/f7b28e66ac9617603622491950bda77a)
- [ClearTax e-invoice State Code Master](https://docs.cleartax.in/cleartax-docs/e-invoicing-api/e-invoicing-api-reference/resources-and-master/state-master)
- [Vertex India IRP supplier state codes](https://developer.vertexinc.com/einvoicing/docs/india-b2b-suppliers-state-code)

#### 5.1 Structure (15 characters)
| Pos | Len | Meaning |
|---|---|---|
| 1–2 | 2 | State code (table 5.3) |
| 3–12 | 10 | PAN of the holder (`AAAAA9999A`). The 4th PAN char is the holder type (P individual, C company, F firm, H HUF, etc.) |
| 13 | 1 | Entity number for the same PAN in the same state: `1`–`9`, then `A`–`Z`. Never `0` (stdnum rejects 0). |
| 14 | 1 | `Z` by default (stdnum requires `Z`) |
| 15 | 1 | Check character, `0`–`9` / `A`–`Z` |

- Regex for normal taxpayers: `^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$`
- Special registrations (UIN for embassies/UN bodies, NRTP, OIDAR, TDS/TCS) use different patterns. **UNVERIFIED** detail; the MVP can reject them, or accept them with a "manual" flag.
- The **algorithm is not in the CGST Act or Rules**. It is GSTN's system validation as implemented by python-stdnum and others. An official GSTN spec document is **UNVERIFIED**.
- A valid checksum proves only that the format is well-formed, not that the GSTIN is active. Checking that needs the GST portal or a GSP API, which is out of scope.

#### 5.2 Check-digit algorithm (Luhn mod 36)
Alphabet `0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ`. Code point = index, so `0`→0 … `9`→9, `A`→10 … `Z`→35.

1. Take the first 14 characters.
2. For position i = 1..14 counted from the **left**, set the factor to **1 for odd i and 2 for even i**. (This is the same as Luhn's "double every second char from the right", counted with the check char at the far right.)
3. product = code_point × factor.
4. addend = (product div 36) + (product mod 36), i.e. the sum of the product's base-36 digits.
5. total = Σ addend.
6. check_value = (36 − (total mod 36)) mod 36.
7. The check character = alphabet[check_value].

To validate, recompute the check from the first 14 characters and compare it with the 15th.

**Worked example with a fictitious GSTIN** (made up for this document; not a real business): first 14 chars `24AAACZ9999K1Z` (state 24 Gujarat, fictitious PAN `AAACZ9999K`, entity 1, `Z`).

| i | char | code | factor | product | div 36 | mod 36 | addend | running |
|---|---|---|---|---|---|---|---|---|
| 1 | 2 | 2 | 1 | 2 | 0 | 2 | 2 | 2 |
| 2 | 4 | 4 | 2 | 8 | 0 | 8 | 8 | 10 |
| 3 | A | 10 | 1 | 10 | 0 | 10 | 10 | 20 |
| 4 | A | 10 | 2 | 20 | 0 | 20 | 20 | 40 |
| 5 | A | 10 | 1 | 10 | 0 | 10 | 10 | 50 |
| 6 | C | 12 | 2 | 24 | 0 | 24 | 24 | 74 |
| 7 | Z | 35 | 1 | 35 | 0 | 35 | 35 | 109 |
| 8 | 9 | 9 | 2 | 18 | 0 | 18 | 18 | 127 |
| 9 | 9 | 9 | 1 | 9 | 0 | 9 | 9 | 136 |
| 10 | 9 | 9 | 2 | 18 | 0 | 18 | 18 | 154 |
| 11 | 9 | 9 | 1 | 9 | 0 | 9 | 9 | 163 |
| 12 | K | 20 | 2 | 40 | 1 | 4 | 5 | 168 |
| 13 | 1 | 1 | 1 | 1 | 0 | 1 | 1 | 169 |
| 14 | Z | 35 | 2 | 70 | 1 | 34 | 35 | **204** |

204 mod 36 = 24, and (36 − 24) mod 36 = **12**, which is alphabet[12] = **`C`**. The full fictitious GSTIN is **`24AAACZ9999K1ZC`**.

I verified the implementation with a script, and it also reproduces the worked example published in the gist above. That example is not repeated here because it may be a real GSTIN.

Reference implementation:
```python
A = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
def gstin_check_char(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14.upper()):
        p = A.index(ch) * (1 if i % 2 == 0 else 2)
        total += p // 36 + p % 36
    return A[(36 - total % 36) % 36]
```
Alternative: use `stdnum.in_.gstin.validate()` from python-stdnum (LGPL). It also validates the PAN part and the state code, but its state table lacks 38 Ladakh in the 2.2 source I read, so check the version before relying on it.

#### 5.3 GST state / UT code table
"Tax" shows what replaces SGST for intra-state supplies there.

| Code | State / UT | Tax | Notes |
|---|---|---|---|
| 01 | Jammu and Kashmir | SGST | UT with legislature |
| 02 | Himachal Pradesh | SGST | |
| 03 | Punjab | SGST | |
| 04 | Chandigarh | **UTGST** | |
| 05 | Uttarakhand | SGST | |
| 06 | Haryana | SGST | |
| 07 | Delhi | SGST | UT with legislature |
| 08 | Rajasthan | SGST | |
| 09 | Uttar Pradesh | SGST | |
| 10 | Bihar | SGST | |
| 11 | Sikkim | SGST | |
| 12 | Arunachal Pradesh | SGST | |
| 13 | Nagaland | SGST | |
| 14 | Manipur | SGST | |
| 15 | Mizoram | SGST | |
| 16 | Tripura | SGST | |
| 17 | Meghalaya | SGST | |
| 18 | Assam | SGST | |
| 19 | West Bengal | SGST | |
| 20 | Jharkhand | SGST | |
| 21 | Odisha | SGST | ("Orissa" in older masters) |
| 22 | Chhattisgarh | SGST | |
| 23 | Madhya Pradesh | SGST | |
| 24 | **Gujarat** | SGST | |
| 25 | Daman and Diu | (legacy) | **Merged into 26 from 26 Jan 2020.** Not in the current e-invoice master. Accept for historical data only. |
| 26 | Dadra and Nagar Haveli and Daman and Diu | **UTGST** | |
| 27 | Maharashtra | SGST | |
| 28 | Andhra Pradesh (old) | (legacy) | Pre-bifurcation code. Not in the current e-invoice master. |
| 29 | Karnataka | SGST | |
| 30 | Goa | SGST | |
| 31 | Lakshadweep | **UTGST** | |
| 32 | Kerala | SGST | |
| 33 | Tamil Nadu | SGST | |
| 34 | Puducherry | SGST | UT with legislature |
| 35 | Andaman and Nicobar Islands | **UTGST** | |
| 36 | Telangana | SGST | |
| 37 | Andhra Pradesh | SGST | Current AP code |
| 38 | Ladakh | **UTGST** | Created 2019. The date taxpayers moved from 01 to 38 is **UNVERIFIED**. |
| 96 | Other Country | – | e-invoice POS master only (exports). Not a GSTIN prefix. |
| 97 | Other Territory | – | Areas outside territorial waters (e.g. offshore/EEZ) |
| 99 | Centre Jurisdiction | – | Listed in the Vertex IRP master. Some sources use 96 or 99 for foreign transactions; treat as special. |

Recommendation: seed `State(code, name, is_ut, uses_utgst, is_active)`. Let the delivery address pick from active codes (01–24, 26, 27, 29–38, 97). Keep 25 and 28 inactive.

---

### 6. DPDP Act 2023 and DPDP Rules 2025 (not legal advice)

*Checked 2026-12-20.*

Sources:
- [PIB Backgrounder "DPDP Rules, 2025 Notified" (17 Nov 2025, PDF)](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf)
- [MeitY Rules PDF](https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf). It returned 403 to my fetcher, so rule text was read from the reproduction at [dpdpa.com Rule 6](https://www.dpdpa.com/dpdparules/rule6.html), [Rule 7](https://www.dpdpa.com/dpdparules/rule7.html) and [Rule 8](https://www.dpdpa.com/dpdparules/rule8.html).
- [Chambers summary](https://chambers.com/articles/s-r-data-india-s-digital-personal-data-protection-regime-takes-effect)
- [MeitY compression proposal (SS Rana / Mondaq)](https://www.mondaq.com/india/data-protection/1773554/meity-plans-to-cut-short-dpdp-compliance-timeline-and-notify-cross-border-restrictions-for-sdfs)
- [theprivacylabs: 13 Nov 2026, what starts](https://theprivacylabs.com/blogs/dpdp-13-november-2026-what-starts)

**This section is not legal advice.** Get a lawyer to review the privacy policy and the processing agreement before onboarding paying customers.

#### 6.1 Dates
- **The Act** was enacted on 11 Aug 2023.
- **The Rules** were published in the Gazette on **13 Nov 2025**. PIB says "notified on 14 November 2025".
- **Phased commencement:**
  - **Immediately (13 Nov 2025):** Rules 1, 2, 17–21, covering definitions and the Data Protection Board, together with the corresponding Act provisions on the Board.
  - **+12 months (about 13 Nov 2026, now in force):** **Rule 4, Consent Managers** (registration and obligations). This creates no new obligation for an ordinary data fiduciary.
  - **+18 months (about 13 May 2027):** **Rules 3, 5–16, 22, 23.** These cover notice, security safeguards, breach intimation, erasure and retention, contact details, children's data, rights and grievances, and the other substantive fiduciary obligations.
- **Proposed compression:** in January–February 2026, MeitY consulted on cutting 18 months to 12, plus 3 months for Rule 8(3). As of a secondary report dated 9 Dec 2026, **no amendment had been gazetted**. Treat **13 May 2027** as the operative date, and re-check the eGazette (**UNVERIFIED**). Build compliance in from day 1 anyway.

#### 6.2 Our two roles
- **Data processor:** for the personal data that *customer businesses* put into the app, such as supplier contact persons, their staff and team members' details, and phone numbers and emails on POs. The customer business decides why and how that data is processed, so it is the **data fiduciary**.
- **Data fiduciary:** for our *own* purposes, such as owner and account sign-ups, login and audit data, billing, support and product emails.

#### 6.3 Obligations, by role
**As processor** (the Act puts direct duties mainly on fiduciaries, which then flow to us by contract):
- The fiduciary may engage a processor **only under a valid contract** (Act s.8(2)). Provide a **Data Processing Agreement** in our Terms.
- **Rule 6(1)(f)** requires the fiduciary–processor contract to include reasonable security safeguards. We must actually implement them:
  - encryption, masking or tokenisation
  - access control
  - access logs, monitoring and review
  - backups for continuity
- **Rule 6(1)(e) / Rule 8(3):** **keep logs and the related personal data for at least 1 year**, unless law requires otherwise. This explicitly covers processing done by a processor on the fiduciary's behalf. Design audit logs and retention around it.
- **Breaches:** we should notify the customer **immediately**, so the customer can meet its Rule 7 duties:
  - **without delay** to each affected person and to the Board
  - **a detailed report to the Board within 72 hours** of becoming aware
- **Erasure:** when the fiduciary erases data or withdraws consent, it must cause its processor to erase it too (Act s.8(7)). We need tenant-level export and delete, plus a defined deletion SLA that includes backups.
- Cross-border transfer is permitted unless the government restricts a specific country (Act s.16; no blacklist known), so **Singapore hosting is OK**. Whether any restriction notification exists is **UNVERIFIED**.

**As fiduciary** (owner and user accounts, from 13 May 2027 or earlier if the timeline is compressed):
- **Notice and consent (Rule 3):** a clear, standalone notice listing the data items and specific purposes, with an easy way to withdraw. Contract-necessity and other "legitimate uses" (s.7) may cover core account data. Marketing emails need consent.
- **Security safeguards (Rule 6):** as above.
- **Breach intimation (Rule 7):**
  - To affected users without delay, in plain language: nature, extent, timing, likely consequences, mitigation, protective steps they can take, and a contact.
  - To the Board without delay, then a **detailed report within 72 hours**. The Board can extend this on written request.
- **Retention and erasure (Rule 8):**
  - Erase data when its purpose is served or consent is withdrawn, subject to the 1-year log minimum.
  - Fixed 3-year inactivity erasure with **48-hour advance notice** applies only to Third Schedule classes: large e-commerce, gaming and social media platforms. **Not us.**
- **Contact point (Rule 9 / s.8(9)):** publish the business contact details of a person who can answer data questions, on the website and in responses. A DPO is mandatory only for Significant Data Fiduciaries, which we are not.
- **Rights and grievances (Rules 13–14):** access, correction, update, erasure and nomination. **Respond within 90 days at most.** Provide an in-app or email grievance channel.
- **Children (Rule 10):** verifiable parental consent is needed for under-18s. For a B2B tool, require users to be **18+** in the Terms and don't knowingly onboard children.
- **Penalties (Schedule to the Act):**
  - up to **₹250 crore** for failing to keep reasonable security safeguards
  - up to **₹200 crore** for breach-notification failures or child-data violations
  - up to **₹50 crore** for other violations

#### 6.4 Practical MVP checklist
- [ ] Privacy notice (fiduciary role)
- [ ] DPA clause in Terms (processor role)
- [ ] Grievance email and contact person on the site
- [ ] 18+ clause
- [ ] Audit log retention of at least 365 days
- [ ] Tenant export and delete
- [ ] Encrypted backups (R2 with server-side encryption)
- [ ] Least-privilege staff access
- [ ] Breach runbook with a "customer notified within 24 h" internal target (my suggestion), so customers can meet their 72-hour Board report

---

### 7. SMS OTP in India: DLT requirement and cost (reason to defer)

*Checked 2026-12-20.*

Sources:
- [TRAI TCCCPR 2018 references](https://trai.gov.in/hi/node/10419)
- [TRAI direction 20 Aug 2024 (URL/callback whitelisting)](https://trai.gov.in/sites/default/files/Direction_20082024.pdf)
- [TRAI directions 18 Nov 2025 (pre-tagged variables)](https://trai.gov.in/sites/default/files/2025-11/Directions_18112025_0.PDF)
- [Exotel DLT entity registration](https://developer.exotel.com/docs/sms-support/dlt-entity-registration)
- [Plivo DLT process](https://www.plivo.com/docs/sms/concepts/dlt-registration-process)
- [MSG91 pricing](https://msg91.com/in/pricing)

#### 7.1 DLT requirement
- Under TRAI's **TCCCPR 2018** (in force from 28 Feb 2019, amended in 2025 and again in 2026), **all A2P SMS to Indian numbers, including OTPs, must come from a DLT-registered Principal Entity.** Unregistered traffic is blocked by operators.
- Three registrations are needed:
  1. **Entity** (business) registration
  2. **Header** (sender ID) registration
  3. **Content template** registration (OTP goes under the "service implicit" category)
- Templates must declare variable parts. TRAI directions now require URLs, callback numbers and APK links to be whitelisted (Aug 2024) and every variable to be pre-tagged (Nov 2025).
- Documents needed:
  - business PAN
  - certificate of incorporation (or equivalent)
  - **GST certificate**
  - authorisation letter
  - ID and address proof
- This needs a **registered business entity**, which a solo student project may not have yet.

#### 7.2 Costs
- **DLT entity registration:** about **₹5,900 + GST** one-time on Jio, Airtel or Vi portals (Exotel's figure, marked "approximate"). Registering on one portal syncs to the others in about 5–7 business days. Header and template registration are generally free. Exact current fees and renewal terms are **UNVERIFIED**.
- **Per-SMS:**
  - MSG91 lists **₹0.25/SMS at 5,000 volume**, falling to **₹0.16–0.17** at volume, plus 18% GST. Negotiated rates go down to ₹0.13.
  - So 1,000 OTPs/month ≈ ₹250–300 including GST.
  - OTP-specific product pricing (SendOTP) is **UNVERIFIED**.
- **Hidden cost:** the paperwork, 1–2 weeks of approvals, and template rejections for small wording changes.

#### 7.3 Recommendation
**Defer SMS OTP.** For the MVP use:
- email-based verification and password reset (free tiers in section 2.4)
- optional TOTP 2FA through an authenticator app (`django-otp`)

Revisit SMS (or a WhatsApp authentication template, pricing **UNVERIFIED**) once a registered business entity with a GSTIN exists and customers ask for phone login.

---

### Summary of UNVERIFIED items to re-check before go-live
1. The mapping of Render's legacy Postgres names (`basic-256mb`/`basic-1gb`) to the new IDs, and whether Render charges Indian customers GST.
2. Measured latency from Gujarat to Singapore. Ping a Render Singapore test service from a Jio or Airtel connection.
3. That the GST 2.0 schedule contents match the official CBIC PDFs:
   - Schedule VI = cut and polished diamonds
   - Schedule VII status after 1 Feb 2026
   - 0.1% merchant-exporter notifications still in force
4. The current RCM goods list (4/2017-CT(Rate) as amended), and the s.9(4) notified class.
5. Whether GSTN has an official published check-digit spec. The algorithm itself is consistent across independent implementations.
6. Whether any DPDP Rules amendment compressing the 18-month timeline was gazetted after 9 Dec 2026.
7. Current DLT portal fees, and Brevo, Better Stack and SES details as marked.

---

## Part D. UX research: accessibility, form patterns, competitors, Indic typography, low-end Android

Phase 0 research for a mobile-first Django web app for small Indian businesses (stock, purchase orders, goods receipt, team tasks). Owners are 35–60, staff use cheap Android phones, and the UI is in Gujarati, Hindi and English.

All sources were **checked 2026-12-20** unless a note says otherwise. Anything I could not confirm from a primary source is marked **UNVERIFIED**. The summaries are my own wording.

---

### 1. WCAG 2.2 AA: the criteria that matter for this app

Sources:
- What's new in WCAG 2.2: https://www.w3.org/WAI/standards-guidelines/wcag/new-in-22/
- Understanding 2.4.11: https://www.w3.org/WAI/WCAG22/Understanding/focus-not-obscured-minimum.html
- Understanding 1.4.10: https://www.w3.org/WAI/WCAG22/Understanding/reflow.html
- Understanding 3.3.8: https://www.w3.org/WAI/WCAG22/Understanding/accessible-authentication-minimum.html

WCAG 2.2 became a W3C Recommendation on 5 Oct 2023. It adds 9 success criteria, 6 of them at A or AA. SC 4.1.1 Parsing is now obsolete and has been removed.

#### New in 2.2 (A/AA)

| SC | Level | What it requires | What it means for us |
|---|---|---|---|
| **2.4.11 Focus Not Obscured (Minimum)** | AA | A focused control must not be completely hidden by content we created. Partial overlap is allowed at AA. | Our sticky bottom action bar ("Save", "Receive") and sticky header can cover the field that has focus when someone tabs, or when the on-screen keyboard pushes the layout up. Fix: put `scroll-padding-top` / `scroll-padding-bottom` on `html`, equal to the bar heights (W3C technique C43). Toasts must not cover focused fields. Prefer modal dialogs to floating non-modal panels. |
| **2.5.7 Dragging Movements** | AA | Anything done by dragging must also be possible with a single tap or click. | Do not build drag-only features: no drag-to-reorder PO lines, no Kanban drag for task status, no swipe-only delete. Always provide buttons as well (up/down, a "Move to Done" button, a "Delete" button in a menu). |
| **2.5.8 Target Size (Minimum)** | AA | Pointer targets must be at least **24×24 CSS px**, or have enough empty space around them (24 px circles centred on targets must not overlap). Exceptions cover inline links in text, an equivalent control elsewhere on the page, browser-native controls, and cases where the size is essential. | 24 px is only the legal floor. For older owners and cheap phones we should aim for **44–48 px** (UX4G uses 44×44 as its minimum). Watch the small "x" remove-line icon, the qty +/- steppers, the checkbox in table rows, and pagination. |
| **3.2.6 Consistent Help** | A | If help (phone or WhatsApp number, help link, chat) appears on several pages, it must stay in the same relative order. | Put "Help / call us / WhatsApp support" in one fixed place, such as the footer of the menu drawer, on every page. |
| **3.3.7 Redundant Entry** | A | Within one process, do not ask for information the user already gave. Auto-fill it or offer it for selection. | Receiving goods should pre-fill supplier, items and ordered quantities from the PO. PO to bill should carry over lines and prices. "Ship to = my business address" should be pre-filled. When a multi-step form fails validation, keep every entered value. |
| **3.3.8 Accessible Authentication (Minimum)** | AA | No cognitive function test (remembering a password, solving a puzzle, transcribing a code) unless there is an alternative or something that helps, such as a password manager or paste. | **Never block paste** in password or OTP fields. Use correct `autocomplete` values (`username`, `current-password`, `new-password`, `one-time-code`). Offer a show/hide password toggle. Do **not** split an OTP into 6 boxes unless pasting fills all of them. Do not use text or maths CAPTCHAs. Magic links (email or WhatsApp login links) and passkeys/WebAuthn are compliant options. Remembering a phone number or email address does *not* count as a cognitive test, but a site-specific username does. |

AAA only, but worth knowing: 2.4.12 Focus Not Obscured (Enhanced), 2.4.13 Focus Appearance (focus ring area at least equal to a 2 px perimeter, contrast at least 3:1), and 3.3.9.

#### Key 2.0/2.1 criteria for this app

Understanding pages are at `https://www.w3.org/WAI/WCAG22/Understanding/<slug>.html`.

| SC | Requirement | Concrete for us |
|---|---|---|
| 1.3.1 Info & Relationships (A) | Structure must be in the markup. | Use real `<label for>`. Group radios and the date parts in `<fieldset><legend>`. Data tables need `<th scope>`. Use headings for each section. |
| 1.3.5 Identify Input Purpose (AA) | Fields about the user carry `autocomplete` tokens. | Use `name`, `tel`, `email`, `organization`, `street-address`, `postal-code`. GOV.UK states this is required. |
| 1.4.3 Contrast (Minimum) (AA) | Text needs **4.5:1**, or 3:1 for large text (at least 18.66 px bold or 24 px). | Grey placeholder and hint text often fails this. Status pills (e.g. "Partially received") need 4.5:1 text on the pill background. |
| 1.4.4 Resize Text (AA) | Text must work at 200%. | Android's system font scaling makes this a real case. Use `rem`/`em` units and never fixed-height rows. |
| 1.4.10 Reflow (AA) | No two-direction scrolling at **320 CSS px** wide (equivalent to 1280 px at 400% zoom). | Everything must work at 320 px. **Data tables are exempt** and may scroll sideways inside their own container. The heading, search, filters and pagination around the table are not exempt and must reflow. Better still, use stacked "cards" for lists on mobile. |
| 1.4.11 Non-text Contrast (AA) | UI component boundaries, focus indicators and meaningful icons need **3:1**. | Input borders must reach 3:1 against the background. UX4G's own token audit found its default control border at 1.21:1, a failure we should avoid copying. |
| 1.4.12 Text Spacing (AA) | Layout must survive increased line, letter and word spacing. | This matters doubly for Indic scripts (see §5). Do not give buttons fixed heights. |
| 2.1.1 Keyboard (A), 2.4.7 Focus Visible (AA) | Everything must be operable by keyboard and focus must be visible. | Some shop staff use Bluetooth barcode scanners, which act as keyboards. Keep the default focus ring or a stronger one. |
| 2.4.2 Page Titled (A) | Each page has a descriptive title. | Use the pattern "Receive goods – PO-0042 – Karobar". Prefix it with "Error: " when the form has errors (GOV.UK). |
| 2.4.6 Headings and Labels (AA) | Headings and labels must be descriptive. | |
| 3.1.1 / 3.1.2 Language of Page / Parts (A/AA) | Set `lang` correctly. | Use `<html lang="gu">`, `"hi"` or `"en"` to match the UI language. Mark mixed-language parts (e.g. English item names in a Gujarati UI) with `lang="en"`. See §5. |
| 3.3.1 Error Identification (A) | Identify the field in error and describe the error in text. | Do not rely on a red border alone. |
| 3.3.2 Labels or Instructions (A) | Labels must be visible. | Do not use placeholder-as-label. |
| 3.3.3 Error Suggestion (AA) | Say how to fix the error. | For example, "Enter quantity as a whole number, like 12". |
| 3.3.4 Error Prevention (Legal, Financial, Data) (AA) | Financial or legal submissions must be reversible, checked, or confirmed. | Sending a PO to a supplier, recording a payment, and stock adjustments all qualify. Provide a review step ("check answers") **or** undo/cancel. |
| 4.1.2 Name, Role, Value (A) | Custom widgets expose their name, role and state. | Prefer native `<select>`, `<input>` and `<button>`. |
| 4.1.3 Status Messages (AA) | Status updates must be announced without moving focus. | "Saved", "PO sent", "3 items low on stock", and search result counts should go in `role="status"` / `aria-live="polite"`. Use `role="alert"` only for urgent messages. The full-page error summary is different: GOV.UK moves focus to it. |

---

### 2. GOV.UK Design System: form and error patterns

These are the patterns to copy in concept. We do not copy the GOV.UK brand or fonts.

| Pattern | Link | Key rules |
|---|---|---|
| Question pages | https://design-system.service.gov.uk/patterns/question-pages/ | Start with **one question per page** and group questions only if research shows it helps. Use the `<label>`/`<legend>` **as the `<h1>`** so screen readers do not hear it twice. Always include a **Back** link that returns the previous page in the state the user left it. The button says **"Continue"**, not "Next", and is left-aligned. |
| Text input (labels and hints) | https://design-system.service.gov.uk/components/text-input/ | Put the label above the field, in sentence case, with no colon. **No placeholder text.** The hint is one short sentence with no links. Size each field to its expected content. Use `inputmode="numeric"` for whole numbers and `inputmode="decimal"` for decimals. **Avoid `type="number"`**. Set `spellcheck="false"` on codes and references. Put prefixes and suffixes (₹, kg) outside the input, also state the unit in the label or hint, and accept it if the user types the symbol. |
| Validation | https://design-system.service.gov.uk/patterns/validation/ | **Validate on submit, not on blur or while typing.** Live validation is the exception (e.g. character count). Always validate on the server as well. Turn off HTML5 validation (`novalidate`, no `required` attribute). Accept format variations such as spaces, hyphens, and pasted junk. Re-show the page with all values kept, add "Error: " to the start of `<title>`, show the error summary and move focus to it, and put an inline message next to each field. |
| Error summary | https://design-system.service.gov.uk/components/error-summary/ | At the top of `<main>`, below the back link and above the `h1`. Heading: "There is a problem". Show it even for a single error. **Move keyboard focus to it.** Each item links to its field. For a multi-part date it links to the first wrong part, and for radios or checkboxes to the first option. Wording matches the inline message exactly. |
| Error message | https://design-system.service.gov.uk/components/error-message/ | Placed after the label and hint, before the input, with a red left border. It carries a visually hidden **"Error:"** prefix, which is translatable, so we need Gujarati and Hindi versions. Be specific, plain and positive. Missing input gets an instruction ("Enter quantity received"). Wrong values get a description ("Quantity must be 500 or less"). **Avoid** "valid/invalid", "please", "sorry", "oops", "forbidden/illegal", "you forgot", and generic text such as "This field is required". Reuse the label's words. Never clear the fields. |
| Date input | https://design-system.service.gov.uk/components/date-input/ | Use three fields (day, month, year) for dates people already know, with `inputmode="numeric"`. Accept month names and abbreviations ("jan"). **Never auto-advance focus.** The hint gives an example ("For example, 27 3 2007"). Highlight only the wrong part when only one part is wrong. Error priority is missing, then impossible, then rule-breaking. Dates people do not know are a separate pattern ("Ask users for dates"). For our app, PO and receive dates should **default to today** with a "Change" option. |
| Button | https://design-system.service.gov.uk/components/button/ | Use sentence-case verb labels that say what happens ("Save and continue", "Send to supplier", "Add another item"). **Avoid disabled buttons**: they have poor contrast, confuse people, and do not explain why. Let the user press the button and then show errors. Use warning (red) buttons only for serious actions that cannot be undone, always with a confirmation step and never relying on colour alone. To prevent double submission, use `data-prevent-double-click` plus **server-side idempotency**, and show a "Saving…" state on slow connections. |
| Check answers | https://design-system.service.gov.uk/patterns/check-answers/ | A review page before final submit, using a summary list with a "Change" link on each row. Each link has visually hidden text such as "Change supplier". After a change, return the user straight to check answers. Show "Not provided" for skipped optional answers. The button names the action ("Accept and send", "Send purchase order"). Above the button, state that nothing is sent until they press it. For several items of the same kind, use summary cards. |
| Confirmation page | https://design-system.service.gov.uk/patterns/confirmation-pages/ | A green panel with the reference number (e.g. "PO-0042"), then "What happens next", contact details, and next-step links. Give a way to keep a record, such as a PDF. Do not put links or buttons inside the green panel, because of focus and contrast problems. Allow the page to be revisited or bookmarked. |

**How to adapt this for us.** One-question-per-page is too slow for repeat daily tasks like receiving 20 items. Use it for **rare or first-time flows**: setup, adding a supplier, onboarding. Use **one compact page plus check answers** for POs. Keep the validation, error summary, error message, button and confirmation rules everywhere.

---

### 3. UX4G (Government of India design system)

Sources:
- Home: https://www.ux4g.gov.in/
- Foundations: https://ux4g.gov.in/foundations
- FAQ: https://ux4g.gov.in/resources/faq
- Copyright and licence: https://ux4g.gov.in/copyright
- Design spec: https://web.ux4g.gov.in/skills/Design.md
- Docs: https://doc.ux4g.gov.in/ (legacy) and https://web.ux4g.gov.in (current Storybook)

- **What it is.** "UX4G Design System 3.0", built by MeitY and the National e-Governance Division (NeGD), with Digital India Corporation credited. It claims 50+ components and patterns, design tokens, a Figma kit, an Accessibility Widget, and web (Storybook: HTML/React/Angular) and Flutter libraries.
- **Principles.** No formal list is published. The themes are:
  - designing around real government workflows (Aadhaar auth, grievance, certificates)
  - compliance built into components (DPDP Act 2023 consent, GIGW 3.0, Right to Service SLAs)
  - an extensible core that departments contribute back to
  - inclusion of low-literacy users, kiosk operators (VLEs), and 2G networks
  The last point comes from search-result summaries of the site and is **partly UNVERIFIED**.
- **Components relevant to us:** form field, input, OTP entry, dropdown, radio/checkbox, date picker, file upload, sign-in plus OTP verification, payment summary, and session-expiry messaging.
- **Accessibility stance.** It targets a **WCAG 2.1 AA** baseline plus GIGW 3.0 (Indian government web guidelines). It does **not** claim 2.2. The FAQ states plainly that using UX4G does not make a site compliant and an audit is still needed. Its spec sets 4.5:1 text contrast, 3:1 non-text contrast, 44×44 px touch targets, and visible focus on all interactive elements. It also asks that disabled state not be the only signal (use `aria-disabled` plus explanatory text). The spec openly lists its own contrast failures, e.g. a default control border at 1.21:1.
- **Typography.** It uses **Noto Sans** as the single family, which covers Devanagari, Gujarati and the other Indic scripts through sibling families. Sizes run from 11 to 60 px. The Body styles go from 18/24 down to 12/16 (size/line-height in px), and line-heights are fixed px values.
  - **UNVERIFIED:** I found no documented line-height adjustment for Indic scripts. The body ratios are about 1.33 (e.g. 18/24), which is Latin-style spacing and probably too tight for Devanagari and Gujarati (see §5).
- **Multilingual / Indic guidance.** The Foundations page lists "F-08 Content Design System: plain-language standards and multilingual content guidelines". I could not read the content of that page. It is **UNVERIFIED** whether UX4G gives concrete Indic rules. The home page shows only an English language selector.
- **Forms and errors.** The spec gives no validation or error-wording guidance, only colours (error text `#8A1A16` light). For forms, **GOV.UK is the stronger reference**.
- **Licence.** The copyright page says UX4G 3.0 is **MIT-licensed**, covering code, specs, docs, icons, Figma files and tokens. Government emblems, the national flag, department logos, the UX4G name and logo (trademark), and third-party dependencies are excluded. The FAQ says it is "free to use for government departments" but does not mention private use. MIT would allow it, but we only study the patterns anyway.
- **Bootstrap?** **Historically yes, now no.** v1/v2 were Bootstrap-derived (legacy docs use `data-bs-*`, Offcanvas, Scrollspy, and so on). v3 ships its own `ux4g-` prefixed classes with zero runtime dependencies. The full CSS is about 820 KB (about 98 KB gzipped) with no components-only build, which is heavy for low-end phones and another reason **not to adopt it**. We take the patterns and tokens as inspiration only.

---

### 4. Competitors

#### 4a. Zoho Inventory (India)

Docs (the US help pages are the same product):
- Purchase orders: https://www.zoho.com/us/inventory/help/purchase-orders/purchase-order-creation.html
- Purchase receives: https://www.zoho.com/us/inventory/help/purchase-orders/purchase-receive.html
- Bills: https://www.zoho.com/us/inventory/help/purchase-orders/bills.html
- Approvals: https://www.zoho.com/us/inventory/help/transaction-approval/transaction-approval-process.html
- WhatsApp: https://www.zoho.com/us/inventory/help/integrations/whatsapp-integration.html
- Adjustments: https://www.zoho.com/in/inventory/help/items/inventory-adjustments.html

- **PO statuses:** Draft, Issued (sent to vendor), Partially Received, Received, and Cancelled. Billing is tracked **separately**, with filters such as "Billed and not received" and "Received and not billed".
- **PO editing rules:** Only Draft and Issued POs can be edited. A PO can only be deleted if it has no bills or receives. You can "cancel items" for the unreceived remainder instead of cancelling the whole PO, and cancelled items can be reopened.
- **Approval:** This is optional and per module (POs, bills, stock adjustments, transfer orders). The flow is Draft, then Submit, then Approved or Rejected, where rejection needs a reason and the creator edits and resubmits. Approvers can approve their own transactions. Approval cannot be undone; the transaction has to be voided and moved back to draft.
- **Sending:** POs go by email with a PDF. The Vendor Portal lets suppliers accept or reject POs. The WhatsApp integration needs the **WhatsApp Business API**, a Facebook Business Manager account, paid message credits, and templates approved by Meta (up to 24 h). The Inventory WhatsApp page lists sales-side documents only. A WhatsApp PO template is mentioned only in Zoho Books release notes, so **WhatsApp for POs in Inventory is UNVERIFIED**. This is heavy machinery for a small shop.
- **Receiving:** A "Purchase Receive" is created from the PO with a receive number and date. You enter the quantity per line, or scan items. It can be saved as **In transit** or **Received**. Stock on hand is driven by receives. Partial receipt works by making several receives against one PO, and the PO becomes Partially Received. The PDF does not cover over-receipt rules.
- **PO to bill:** Use "Convert to Bill" from the PO, or from a receive so that you **bill only what was received**. Several issued POs from the same vendor can go into one bill.
- **Bills and payments made:** Bill statuses are Draft (no effect on accounts), Open, Overdue, Partially Paid, Paid, and Void. "Record Payment" on the bill takes an amount and a date and updates the status. Payments are listed under "Payments Made". A paid or partly paid bill is locked from editing.
- **Stock adjustments:** **Quantity** adjustments correct the count; you type either the new quantity or the difference and the other is calculated. **Value** adjustments write cost down or up. Both need a **reason** chosen from a list the user can edit (reasons in use can only be made inactive) and an account, and can be saved as Draft or "Adjusted".
- **Pricing in India** (https://www.zoho.com/in/inventory/pricing/), per org per month, billed annually, excluding GST:

  | Plan | Price | Orders/mo | Users | Locations |
  |---|---|---|---|---|
  | Free | ₹0 | 50 | 1 | 1 |
  | Standard | ₹999 | 500 | 3 | 2 |
  | Premium | ₹2,299 | 3,000 | 5 | 4 |
  | Plus | ₹4,999 | 7,500 | 10 | 6 |
  | Enterprise | ₹7,499 | 15,000 | 10 | 10 |

#### 4b. Vyapar

Sources:
- Stock guide: https://vyaparapp.in/guides/how-to-manage-stock-inventory-in-vyapar
- Feature list: https://vyaparapp.in/blog/vyapar-app-complete-feature-list-all-about-your-favorite-billing-software/

- **POs:** The list is filtered as **open or closed**. A PO is **converted to a purchase bill "in one click"** when goods arrive, and stock rises when the purchase bill is saved; the PO itself does not affect stock. POs and bills can be shared by **WhatsApp**, email or print, and there is a setting to share as an **image instead of a PDF**, which works well on WhatsApp.
  - **UNVERIFIED:** whether there is any separate GRN or partial-receipt step. It appears that partial receipt is handled by editing the converted purchase.
  - **UNVERIFIED:** whether there is any approval workflow. None was found.
- **Stock adjustment:** From the item page, choose "Adjust Stock", then pick add or reduce, enter the quantity and a free-text reason/details. The item report shows the adjusted quantity alongside sale and purchase quantities. Low-stock alerts are based on a minimum quantity per item. Godowns (locations) are supported.
- **Payments to suppliers:** **"Payment-Out"** can be linked to specific bills, can include a discount, and can be confirmed by SMS. The Parties list shows **what you owe and what you are owed** for each party. There are automatic payment reminders after N days overdue.
- **Pricing: UNVERIFIED.** The official pricing page did not render. Third-party sources from 2026 quote roughly ₹4,399/yr for Silver and ₹4,799/yr for Gold (desktop + mobile), roughly ₹699–799/yr for Android-only plans, and a free mobile tier.

#### 4c. myBillBook (optional)

Pricing from https://mybillbook.in/pricing-plans (prices were shown with strike-through "discounts"; GST treatment not stated):
- Plus: ₹3,490/yr, 1 user + CA, Android/iOS/Web
- Pro: ₹3,990/yr, adds desktop and 500 SMS/WhatsApp messages a year
- Pro Max: ₹570/mo billed yearly, 2 businesses, 3 users

There is no free plan, only a trial and a 7-day money-back guarantee. Its PO-to-purchase flow is **UNVERIFIED**; I found no help article.

#### 4d. TallyPrime (optional)

Source: https://help.tallysolutions.com/purchase-order-tally/ and the Tally purchase-to-sale guide.

The classic Indian flow is **Purchase Order, then Receipt Note (GRN), then Purchase invoice**, linked by a "tracking number". **Rejections Out** handles goods rejected at receipt (before the bill). A **Debit Note** handles returns after the bill. Tally's own guide calls unlinked tracking numbers the #1 cause of messy books ("Purchase Bills Pending"). Accountants know this vocabulary, but most shop staff do not.

#### What to copy vs simplify

**Copy (concepts):**
- PO status derived from receipts: Draft, Sent, Partly received, Fully received, Cancelled/Closed.
- "Receive" pre-filled from the PO, with ordered minus already-received shown per line (this also satisfies SC 3.3.7).
- **Multiple receives per PO** for partial deliveries.
- Close the remainder of a PO instead of cancelling the whole order (Zoho's "cancel items").
- "Bill only what was received".
- A mandatory reason on stock adjustments, chosen from a short editable list: Damaged, Expired, Lost/Theft, Count correction, Free sample, Other + note. Reasons in use are deactivated, never deleted.
- Supplier dues ("you owe ₹X") shown on the supplier page, as Vyapar does.
- Record a payment against one or more bills, with partly-paid status.
- WhatsApp sharing of the PO as a PDF **and** as an image.
- Optional owner approval for POs above a limit, with a reason on reject.

**Simplify for non-technical users:**
- Do **not** require WhatsApp Business API setup. Use the phone's own share sheet (Web Share API with a PDF file) or a `wa.me` link with text and a PDF link.
- One word for receiving, e.g. "माल आया / માલ આવ્યો / Goods received". Do not expose "GRN", "Receipt Note" or "Tracking No."
- Hide "In transit".
- Use **quantity-only** adjustments by default. Put value adjustment behind an owner-only "Change cost" action.
- Do not use Zoho-style double status (received x billed) on the main list. Show one plain status plus a "Bill pending" badge.
- No accounts or ledgers on adjustments.
- Approval off by default, enabled per business by the owner.
- Use "Send to supplier" instead of "Issue".
- Rejections at the door are handled inside the receive screen ("Received 45 of 50; 5 returned/damaged") rather than as a separate voucher.

---

### 5. Indic typography on the web

Sources:
- Why use `lang`: https://www.w3.org/International/questions/qa-lang-why
- Devanagari layout requirements (Draft Note, 20 Mar 2026): https://www.w3.org/TR/deva-lreq/
- Gujarati gap analysis (Note, 31 May 2025): https://www.w3.org/TR/gujr-gap/
- Google Fonts vertical metrics guide: https://googlefonts.github.io/gf-guide/metrics.html
- `font-variant-numeric`: https://developer.mozilla.org/en-US/docs/Web/CSS/font-variant-numeric
- `font-feature-settings`: https://developer.mozilla.org/en-US/docs/Web/CSS/font-feature-settings

**Line-height and size.** No W3C or Google *normative* number exists. The W3C Devanagari and Gujarati documents list line-height and baselines as open questions, and Google's metrics guide says its Latin rules "probably won't fully work" for Devanagari. Practitioner consensus is:
- body text at **at least 16 px** (Indic scripts are often listed as "tall/dense" scripts needing 16 px or more)
- **line-height about 1.6–1.8 for Devanagari and Gujarati**, versus about 1.4–1.5 for Latin, because of matras above the headline and conjuncts and vowel signs below the baseline

These numbers are **UNVERIFIED as a standard**; they are practitioner guidance, so test with real strings. Use **unitless** line-height. Practical rules:
- Set body to `font-size: 1rem` (16 px), or 17–18 px for owner-facing pages.
- Use a `:lang(hi), :lang(gu) { line-height: 1.7 }` override.
- Never give buttons, chips or table rows a fixed `height`; use padding and `min-height` instead, or the top matras get clipped.
- Do not put `overflow: hidden` on single-line labels without vertical padding.

**Narrow layouts (360 px).**
- Hindi and Gujarati UI strings are often **20–40% longer** than English (UNVERIFIED figure), and long compound words occur. Design every label at its longest translation. Let button text wrap onto 2 lines instead of truncating. Use stacked label-above-field layouts, not side-by-side.
- Truncating with `text-overflow: ellipsis` is risky. Browsers now keep Indic grapheme clusters intact (Unicode 15.1 fix, per the Gujarati gap analysis #87), but a truncated item name loses meaning. Show the full name on a second line, or wrap it, in lists and cards.
- **Never use `letter-spacing` on Indic text.** It breaks half-form conjuncts in all three engines (Gujarati gap #117, unfixed). Also never use `text-transform: uppercase` for "caps" styling, which only works for Latin.
- Do not style part of a syllable (e.g. highlighting a search match inside a word). Wrapping half a syllable in a `<span>` breaks its shaping (gap #89). Highlight whole words.
- Mixed-script lines (e.g. Gujarati with English item names and numbers) can have baselines that do not line up (gap #96). Pick fonts with matched metrics, such as the Noto family, and test.
- Underlines can collide with matras. Prefer `text-underline-offset` and/or `text-decoration-skip-ink: auto`.

**The `lang` attribute.** It lets the browser pick the right font and the screen reader (TalkBack) switch to a Hindi or Gujarati voice, and it drives hyphenation, spell-check and CSS `:lang()`.
- Set `<html lang="gu|hi|en">` from the user's chosen UI language. Django's `{% get_current_language %}` provides this.
- Wrap user data in another script with its own `lang`, e.g. an English SKU inside a Gujarati page.
- Without `lang`, Android falls back to system fonts and TalkBack may read Gujarati with the wrong voice or spell it out.

**Tabular numbers.**
- Use `font-variant-numeric: tabular-nums` instead of `font-feature-settings: "tnum"`. MDN recommends the `font-variant-*` properties whenever possible because they are more predictable and do not reset other features. It has been Baseline widely available since Jan 2020.
- If the font has no `tnum` feature, the property is silently ignored.
  - **UNVERIFIED:** whether Noto Sans Devanagari or Gujarati include `tnum`. Check with fontTools or the Google Fonts glyph view in Phase 1.
- Fallbacks if the font lacks it:
  1. Render numeric cells in a Latin font that has `tnum` (Noto Sans, Inter, Roboto or the system UI font). The digits are Latin (0–9) anyway if we use Western digits.
  2. A `unicode-range`-scoped `@font-face` that sends only U+0030–0039 to a tnum-capable font.
  3. Right-align amount columns and use a monospace font for numbers only as a last resort.
- **Decision needed:** whether to show **Western digits (0–9) or Gujarati/Devanagari digits (૦–૯ / ०–९)**. Most Indian business apps use Western digits even in Indic UIs (UNVERIFIED, but common practice). There is no per-element browser control for native digits (gap #91). Keep stored values Western and format for display, using Indian grouping 1,23,456 with `Intl.NumberFormat('en-IN')`. Accept both digit sets in input and normalise on the server.

---

### 6. Mobile web on low-end Android in India

Source: StatCounter (data for **Nov 2026**, checked 2026-12-20)
- https://gs.statcounter.com/screen-resolution-stats/mobile/india
- https://gs.statcounter.com/browser-market-share/mobile/india
- https://gs.statcounter.com/os-market-share/mobile/india

**Devices.**
- Android has 94.75% of mobile OS share in India; iOS has 5.2%.
- The top viewport is **360×800 at 15.4%**, followed by 393×873 (6.6%), 384×832, 385×854, 393×876 and 360×804. **Design for a 360 px base**, test at 320 px (WCAG reflow), and expect heights of about 640–800 px once the browser UI and keyboard are subtracted.
- With the on-screen keyboard open, a sticky bottom bar can leave only about 250–300 px visible. Use `interactive-widget=resizes-content` in the viewport meta, or hide the sticky bar while an input has focus (UNVERIFIED best value, so test on a device).

**Browsers.** Chrome has **90.7%**, followed by Opera 4.2%, Safari 2.9%, UC Browser 1.1% and Samsung Internet 0.65%. UC Browser and Opera Mini do not support the Web Share API (caniuse), so we need a fallback.

**Performance.**
- Alex Russell's "Performance Inequality Gap 2024" budget for a 3 s load on a P75 device and network is about **730 KiB total, at most about 365 KiB compressed JS** (https://infrequently.org/; figure from search summary, **re-check the original**). For a Django server-rendered app, aim far lower: under 50 KB of JS (e.g. HTMX or Alpine-size), progressive enhancement, and forms that work without JS.
- **Fonts:**
  - Subset with `unicode-range`. Self-host WOFF2 Noto Sans, Noto Sans Devanagari and Noto Sans Gujarati, split by script so that an English user never downloads Gujarati glyphs (web.dev: https://web.dev/articles/reduce-webfont-size and https://web.dev/articles/font-best-practices).
  - Use `font-display: swap`. Preload only the UI-language font.
  - Consider using the **system font** for Latin. Android ships Noto for Devanagari and Gujarati, so we may need **no web font at all** for Indic. That is the fastest option, but rendering varies across OEMs (UNVERIFIED, test on a device).
  - Check the font licence before subsetting. Noto is under the OFL, which allows it.
- Other tips: compress images, avoid big CSS frameworks (UX4G CSS is about 98 KB gzipped), cache static assets aggressively, and use server-side pagination for lists.

**Sharing PDFs to WhatsApp: Web Share API Level 2.**
- Sources:
  - web.dev: https://web.dev/articles/web-share
  - MDN: https://developer.mozilla.org/en-US/docs/Web/API/Navigator/canShare
  - caniuse: https://caniuse.com/web-share
- File sharing (Level 2) shipped **on Android first**. The Chromium intent says it was already on Android before Chrome 89 brought it to Windows and ChromeOS. The exact first Android version (about Chrome 75–76, 2019) is **UNVERIFIED**, but it does not matter for current devices.
- **PDF is a permitted type.** Requirements: HTTPS, and the call must be triggered by a **user tap** (transient activation), not on page load. Feature-detect with `navigator.canShare({ files: [file] })` before calling `navigator.share({ files, title, text })`.
- Flow: on a tap, `fetch` the server-rendered PDF, build `new File([blob], 'PO-0042.pdf', { type: 'application/pdf' })`, check `canShare`, and call `share()`. The user then picks WhatsApp in the Android share sheet and chooses the supplier chat.
- Caveats:
  - fetch the PDF **before** the tap if it is slow, because transient activation can expire during a long `await` (UNVERIFIED timing, so pre-generate or prefetch)
  - WhatsApp may ignore the `text` field when files are shared (UNVERIFIED)
  - UC Browser and Opera Mini have no support, so fall back to a download link plus the `wa.me` link
- **wa.me click-to-chat** (WhatsApp Help Center: https://faq.whatsapp.com/5913398998672934):
  - `https://wa.me/<number>` uses the full international number with **no "+", leading zeros, spaces, brackets or dashes**, e.g. `https://wa.me/919812345678`.
  - A pre-filled message is `https://wa.me/919812345678?text=<URL-encoded text>`.
  - Without a number, `https://wa.me/?text=...` lets the user choose a contact.
  - It **cannot attach files**. Send the PO text plus a link to the PDF, which should be a short-lived, unguessable signed URL.
  - Store supplier phone numbers in E.164 format and strip the "+" when building the link.

---

### Actionable decisions for Phase 1 (proposal)

1. Base width is 360 px, tested at 320 px. Touch targets are at least 44 px (the WCAG floor is 24). No drag-only interactions.
2. Use the GOV.UK validation model on every form: validate on submit, put an error summary at the top with focus moved to it, show inline errors, prefix the title with "Error:", and keep all values. Never use disabled submit buttons. Prevent double submission on the server with idempotency.
3. Login: phone/email plus OTP or a magic link. OTP uses a single field with `autocomplete="one-time-code"` and `inputmode="numeric"`, and paste is allowed. No CAPTCHA puzzles.
4. Add `scroll-padding` equal to the sticky header and bottom-bar heights, and announce status messages through a `role="status"` region.
5. Indic CSS: `:lang(gu), :lang(hi)` line-height about 1.7, body at least 16 px, no letter-spacing or uppercase, no fixed heights, wrap rather than truncate.
6. Numbers: `font-variant-numeric: tabular-nums` with a Latin tnum fallback font for amounts, Western digits with Indian grouping, and accept native digits on input.
7. PO lifecycle: Draft, Sent, Partly received, Received, Closed/Cancelled, with multiple receives per PO. Stock adjustments are quantity-only with a mandatory reason. Supplier dues and payments are recorded against bills.
8. Sharing: use the Web Share API with the PDF file first, with a fallback to a `wa.me` text plus signed-link URL and a plain download.
9. Keep JS minimal (target under 50 KB), self-host subset WOFF2 fonts per script or use system fonts, and do not use UX4G or Bootstrap CSS.

---

