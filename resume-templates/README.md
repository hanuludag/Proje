# ATS-Friendly Resume Templates (6 Styles)

Six profession-targeted, ATS-parsable resume/CV templates for Etsy. All six
share one consistent layout (Header → Professional Summary → Experience →
Education & Certifications → Skills); each has a distinct visual style.

| # | Template | Style | Fonts (headers / body) |
|---|----------|-------|------------------------|
| 01 | Corporate | Navy & charcoal, serif headers, executive feel | Georgia / Calibri |
| 02 | Tech | Dark slate + electric blue, minimal, letter-spaced caps | Arial / Calibri |
| 03 | Creative | Coral + mustard, soft tinted header block | Verdana / Calibri |
| 04 | Health & Education | Soft green + blue, approachable, sentence-case headings | Calibri |
| 05 | Academic | Black/white/grey classic serif, publication list with hanging indents | Times New Roman |
| 06 | Trades | High-contrast black section bars, bold heavy type | Arial |

## ATS-safe by design

- Single column — no tables, text boxes, columns, or graphics over text
- Standard Word fonts only (Georgia, Calibri, Arial, Verdana, Times New Roman)
- Real Word bullet lists (not pasted symbols), real text everywhere
- US Letter (8.5 × 11 in), one page
- Small text-only "ATS-FRIENDLY" badge in the top-right corner (plain
  bordered text — delete before applying if desired; it parses harmlessly)

## Files

- `dist/docx/` — editable Word templates (all text layers editable)
- `dist/pdf/` — PDF exports (also regenerable from Word via File → Save As → PDF)
- `generate.js` — source generator (docx-js)

## Rebuild

```bash
npm install
npm run build                       # writes dist/docx/*.docx
soffice --headless --convert-to pdf --outdir dist/pdf dist/docx/*.docx
```

Placeholder content is profession-specific per template (finance manager,
software engineer, graphic designer, registered nurse, professor,
electrician) so listing photos look targeted; buyers simply overtype it.
