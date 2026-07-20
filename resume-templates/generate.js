/*
 * ATS-Friendly Resume Template Generator
 * Generates 6 profession-targeted, single-column, one-page US Letter resume
 * templates as editable .docx files. Layout structure is identical across all
 * templates (Header, Professional Summary, Experience, Education &
 * Certifications, Skills); only typography and color differ.
 *
 * Usage: node generate.js   → writes dist/docx/*.docx
 */
const fs = require("fs");
const path = require("path");
const {
  AlignmentType, BorderStyle, Document, LevelFormat, Packer, Paragraph,
  ShadingType, TabStopType, TextRun, convertInchesToTwip,
} = require("docx");

// ---------------------------------------------------------------------------
// Themes — one per Etsy listing style
// ---------------------------------------------------------------------------
const THEMES = [
  {
    id: "01-corporate",
    name: "Corporate",
    headerFont: "Georgia",
    bodyFont: "Calibri",
    accent: "1F3A5F",      // navy
    text: "2E2E2E",        // charcoal
    muted: "5A5A5A",
    rule: "1F3A5F",
    sectionCaps: true,
    sectionBold: true,
    sectionSize: 23,       // half-points
    nameSize: 56,
    nameBold: true,
    nameCaps: false,
    nameColor: "1F3A5F",
    sectionShaded: false,
    headerRuleSize: 8,     // eighths of a point
  },
  {
    id: "02-tech",
    name: "Tech",
    headerFont: "Arial",
    bodyFont: "Calibri",
    accent: "2563EB",      // electric blue
    text: "2B3440",        // dark slate
    muted: "64748B",
    rule: "2563EB",
    sectionCaps: true,
    sectionBold: true,
    sectionSize: 21,
    sectionSpacing: 40,    // letter-spacing (twips of char spacing)
    nameSize: 52,
    nameBold: true,
    nameCaps: true,
    nameColor: "2B3440",
    sectionShaded: false,
    headerRuleSize: 12,
  },
  {
    id: "03-creative",
    name: "Creative",
    headerFont: "Verdana",
    bodyFont: "Calibri",
    accent: "E2725B",      // coral
    accent2: "D9A404",     // mustard
    text: "3A3A3A",
    muted: "7A6A5A",
    rule: "E2725B",
    sectionCaps: true,
    sectionBold: true,
    sectionSize: 22,
    nameSize: 54,
    nameBold: true,
    nameCaps: false,
    nameColor: "E2725B",
    headerShade: "FBF3EF", // soft coral wash behind the name block
    sectionShaded: false,
    headerRuleSize: 12,
  },
  {
    id: "04-health-edu",
    name: "Health & Education",
    headerFont: "Calibri",
    bodyFont: "Calibri",
    accent: "2E7D6B",      // soft green
    accent2: "4A90A4",     // soft blue
    text: "37474F",
    muted: "607D8B",
    rule: "4A90A4",
    sectionCaps: false,
    sectionBold: true,
    sectionSize: 24,
    nameSize: 52,
    nameBold: true,
    nameCaps: false,
    nameColor: "2E7D6B",
    sectionShaded: false,
    headerRuleSize: 8,
  },
  {
    id: "05-academic",
    name: "Academic",
    headerFont: "Times New Roman",
    bodyFont: "Times New Roman",
    accent: "000000",
    text: "1A1A1A",
    muted: "555555",
    rule: "888888",
    sectionCaps: true,
    sectionBold: false,
    sectionSmallCapsLook: true, // caps + slightly smaller, classic journal feel
    sectionSize: 22,
    nameSize: 52,
    nameBold: true,
    nameCaps: true,
    nameColor: "000000",
    sectionShaded: false,
    headerRuleSize: 4,
  },
  {
    id: "06-trades",
    name: "Trades",
    headerFont: "Arial",
    bodyFont: "Arial",
    accent: "111111",
    text: "111111",
    muted: "444444",
    rule: "111111",
    sectionCaps: true,
    sectionBold: true,
    sectionSize: 22,
    nameSize: 56,
    nameBold: true,
    nameCaps: true,
    nameColor: "111111",
    sectionShaded: true,   // solid dark bar with white text — still plain text
    sectionShadeFill: "111111",
    sectionShadeColor: "FFFFFF",
    headerRuleSize: 18,
  },
];

// ---------------------------------------------------------------------------
// Profession-targeted placeholder content (all fields are plain editable text)
// ---------------------------------------------------------------------------
const CONTENT = {
  "01-corporate": {
    name: "Jordan A. Whitfield",
    title: "Senior Finance Manager",
    contact: "jordan.whitfield@email.com  |  (555) 123-4567  |  Chicago, IL  |  linkedin.com/in/jordanwhitfield",
    summary:
      "Finance leader with 10+ years of experience directing FP&A, treasury, and audit functions for Fortune 500 organizations. Trusted advisor to executive teams, known for translating complex financials into clear strategic action.",
    highlights: [
      "Directed $250M annual budget across 4 business units with 98% forecast accuracy",
      "Led ERP migration that cut monthly close time from 12 days to 5",
      "Presented quarterly results to board and audit committee for 6 consecutive years",
    ],
    roles: [
      {
        title: "Senior Finance Manager",
        company: "Meridian Capital Group",
        dates: "2019 – Present",
        bullets: [
          "Manage a team of 8 analysts covering budgeting, forecasting, and long-range planning",
          "Reduced operating expenses 14% through zero-based budgeting initiative",
          "Partner with C-suite on M&A due diligence, supporting 3 acquisitions totaling $120M",
        ],
      },
      {
        title: "Financial Analyst II",
        company: "Hargrove & Lane LLP",
        dates: "2014 – 2019",
        bullets: [
          "Built rolling 18-month cash-flow models adopted firm-wide as reporting standard",
          "Automated variance reporting in Excel/VBA, saving 20 analyst-hours per month",
        ],
      },
    ],
    education: [
      "MBA, Finance — Northwestern University, Kellogg School of Management",
      "B.S. Accounting — University of Illinois Urbana-Champaign",
      "Certified Public Accountant (CPA)  •  Chartered Financial Analyst (CFA) Level II",
    ],
    skills: [
      ["Core Competencies", "FP&A, Financial Modeling, Treasury Management, SOX Compliance, M&A Due Diligence"],
      ["Systems", "SAP, Oracle Hyperion, Microsoft Excel (Advanced), Power BI, QuickBooks"],
      ["Leadership", "Team Management, Board Reporting, Cross-Functional Collaboration, Stakeholder Communication"],
    ],
  },
  "02-tech": {
    name: "Priya Raman",
    title: "Senior Software Engineer",
    contact: "priya.raman@email.com  |  (555) 234-5678  |  Austin, TX  |  github.com/priyaraman  |  linkedin.com/in/priyaraman",
    summary:
      "Full-stack engineer with 8 years of experience building high-scale distributed systems and developer platforms. Passionate about clean architecture, performance, and mentoring engineers.",
    highlights: [
      "Scaled event pipeline from 2M to 40M daily events with 99.99% uptime",
      "Cut cloud spend 31% by re-architecting services onto Kubernetes with autoscaling",
      "Mentored 6 engineers to promotion; led hiring loop for platform team",
    ],
    roles: [
      {
        title: "Senior Software Engineer",
        company: "Lattice Systems",
        dates: "2020 – Present",
        bullets: [
          "Design and own microservices in Go and TypeScript serving 4M monthly active users",
          "Introduced contract testing and canary deploys, reducing production incidents 45%",
          "Lead architecture reviews and on-call rotation for a 12-engineer platform org",
        ],
      },
      {
        title: "Software Engineer",
        company: "Brightpath Labs",
        dates: "2016 – 2020",
        bullets: [
          "Shipped React/Node customer dashboard used by 800+ enterprise accounts",
          "Built CI/CD pipelines in GitHub Actions cutting release cycle from weekly to daily",
        ],
      },
    ],
    education: [
      "B.S. Computer Science — University of Texas at Austin",
      "AWS Certified Solutions Architect – Associate  •  CKA: Certified Kubernetes Administrator",
    ],
    skills: [
      ["Languages", "Go, TypeScript, Python, SQL, Bash"],
      ["Infrastructure", "AWS, Kubernetes, Docker, Terraform, PostgreSQL, Redis, Kafka"],
      ["Practices", "Distributed Systems, CI/CD, Observability, TDD, Agile/Scrum, Code Review"],
    ],
  },
  "03-creative": {
    name: "Maya Solano",
    title: "Senior Graphic Designer & Art Director",
    contact: "maya.solano@email.com  |  (555) 345-6789  |  Portland, OR  |  mayasolano.design  |  behance.net/mayasolano",
    summary:
      "Multidisciplinary designer with 9 years of experience leading brand identity, packaging, and campaign design for consumer brands. Blends strategic thinking with hands-on craft to build brands people remember.",
    highlights: [
      "Rebranded a national beverage line that lifted shelf sales 22% in first quarter",
      "Won 2 Communication Arts awards and 1 ADC Merit for packaging design",
      "Built and led a 5-person studio team across print, digital, and motion",
    ],
    roles: [
      {
        title: "Senior Graphic Designer",
        company: "Copper & Pine Creative",
        dates: "2019 – Present",
        bullets: [
          "Lead visual identity projects end-to-end for 12+ retained brand clients",
          "Direct photo shoots and illustration commissions within brand guidelines",
          "Present concepts to executive stakeholders; maintain 92% first-round approval rate",
        ],
      },
      {
        title: "Graphic Designer",
        company: "Fieldnote Studio",
        dates: "2015 – 2019",
        bullets: [
          "Designed packaging systems for 30+ SKUs across food and lifestyle brands",
          "Created social and email campaign assets driving 3x engagement benchmarks",
        ],
      },
    ],
    education: [
      "BFA, Graphic Design — Rhode Island School of Design (RISD)",
      "Adobe Certified Professional  •  Motion Design Certificate, School of Motion",
    ],
    skills: [
      ["Design", "Brand Identity, Packaging, Typography, Editorial Layout, Motion Graphics"],
      ["Tools", "Adobe Illustrator, Photoshop, InDesign, After Effects, Figma, Procreate"],
      ["Collaboration", "Art Direction, Client Presentation, Creative Briefs, Print Production"],
    ],
  },
  "04-health-edu": {
    name: "Daniel Okafor, RN, BSN",
    title: "Registered Nurse — Med-Surg & Emergency Care",
    contact: "daniel.okafor@email.com  |  (555) 456-7890  |  Columbus, OH  |  linkedin.com/in/danielokafor",
    summary:
      "Compassionate registered nurse with 7 years of acute-care experience across med-surg and emergency departments. Recognized for calm triage under pressure, patient education, and mentoring new graduate nurses.",
    highlights: [
      "Maintained top-decile patient satisfaction (HCAHPS) scores for 3 consecutive years",
      "Precepted 14 new-graduate nurses with 100% first-year retention",
      "Led unit fall-prevention initiative that reduced incidents by 38%",
    ],
    roles: [
      {
        title: "Registered Nurse — Emergency Department",
        company: "Riverside Methodist Hospital",
        dates: "2020 – Present",
        bullets: [
          "Triage and manage care for 40+ patients per shift in a Level II trauma center",
          "Serve as charge nurse for 12-bed pod; coordinate staffing and patient flow",
          "Administer medications and treatments with zero reportable errors since hire",
        ],
      },
      {
        title: "Registered Nurse — Med-Surg",
        company: "Grant Medical Center",
        dates: "2017 – 2020",
        bullets: [
          "Provided bedside care for post-operative patients on a 32-bed unit",
          "Developed discharge-education materials adopted across 3 units",
        ],
      },
    ],
    education: [
      "B.S. Nursing (BSN) — The Ohio State University",
      "Registered Nurse (RN), Ohio Board of Nursing  •  BLS, ACLS, PALS — American Heart Association",
      "Certified Emergency Nurse (CEN), Board of Certification for Emergency Nursing",
    ],
    skills: [
      ["Clinical", "Triage, IV Therapy, Wound Care, Telemetry, Medication Administration, EHR (Epic)"],
      ["Patient Care", "Patient Education, Care Planning, Family Communication, Discharge Coordination"],
      ["Professional", "Preceptorship, Charge Nurse Duties, Interdisciplinary Rounds, Quality Improvement"],
    ],
  },
  "05-academic": {
    name: "Dr. Elena Vasquez",
    title: "Assistant Professor of Environmental Science",
    contact: "elena.vasquez@email.com  |  (555) 567-8901  |  Ann Arbor, MI  |  orcid.org/0000-0000-0000-0000",
    summary:
      "Environmental scientist specializing in freshwater ecology and climate adaptation, with 15 peer-reviewed publications and $1.2M in funded research. Committed teacher and mentor to graduate and undergraduate researchers.",
    highlights: [
      "Principal Investigator on NSF CAREER award ($620K, 2023–2028)",
      "15 peer-reviewed publications; h-index 11; 2 invited keynote lectures",
      "Advisor to 4 PhD and 6 MS students; graduate teaching award, 2024",
    ],
    roles: [
      {
        title: "Assistant Professor, Environmental Science",
        company: "University of Michigan",
        dates: "2021 – Present",
        bullets: [
          "Direct the Freshwater Resilience Lab: 10 researchers, 3 active grants",
          "Teach graduate limnology and undergraduate ecology (150+ students annually)",
          "Serve on editorial board of Journal of Freshwater Ecology",
        ],
      },
      {
        title: "Postdoctoral Research Fellow",
        company: "University of Wisconsin–Madison, Center for Limnology",
        dates: "2018 – 2021",
        bullets: [
          "Led multi-lake study of thermal stratification under climate scenarios",
          "Co-authored 6 publications, including one in Nature Water",
        ],
      },
    ],
    education: [
      "Ph.D. Ecology — University of California, Davis (2018)",
      "B.S. Biology, summa cum laude — University of Oregon (2012)",
    ],
    publications: [
      "Vasquez, E., et al. (2025). Warming-driven shifts in lake mixing regimes across North America. Nature Water, 3(2), 112–124.",
      "Vasquez, E., & Chen, L. (2024). Adaptive management frameworks for freshwater resilience. Ecological Applications, 34(6), e2891.",
      "Full list of 15 publications available at orcid.org/0000-0000-0000-0000",
    ],
    skills: [
      ["Research", "Limnology, Climate Modeling, Field Sampling Design, GIS, R, Python"],
      ["Funding & Writing", "Grant Writing (NSF, EPA), Peer Review, Scientific Communication"],
      ["Teaching", "Curriculum Design, Graduate Mentorship, Course Instruction, Academic Advising"],
    ],
  },
  "06-trades": {
    name: "Mike Kowalski",
    title: "Master Electrician",
    contact: "mike.kowalski@email.com  |  (555) 678-9012  |  Milwaukee, WI  |  License #EL-482913",
    summary:
      "Master electrician with 14 years of residential, commercial, and light-industrial experience. Known for code-perfect installs, zero lost-time incidents, and running crews that finish on schedule.",
    highlights: [
      "Led electrical build-out on 120-unit apartment complex — passed all inspections first time",
      "14 years, zero OSHA recordable incidents across every job site",
      "Supervise and train crews of up to 8 journeymen and apprentices",
    ],
    roles: [
      {
        title: "Master Electrician / Crew Lead",
        company: "Badger State Electric",
        dates: "2018 – Present",
        bullets: [
          "Run full electrical scope on commercial projects valued up to $2.5M",
          "Estimate jobs, order materials, and coordinate with GCs and inspectors",
          "Troubleshoot and repair 480V three-phase systems and motor controls",
        ],
      },
      {
        title: "Journeyman Electrician",
        company: "Lakefront Electrical Services",
        dates: "2012 – 2018",
        bullets: [
          "Wired new-construction residential and remodel projects to NEC code",
          "Installed service panels, generators, and EV charging systems",
        ],
      },
    ],
    education: [
      "Master Electrician License — State of Wisconsin, #EL-482913",
      "Journeyman Apprenticeship — IBEW Local 494, Milwaukee",
      "OSHA 30-Hour Construction  •  NFPA 70E Arc Flash Certified  •  First Aid/CPR",
    ],
    skills: [
      ["Electrical", "NEC Code Compliance, Panel Installation, Conduit Bending, Motor Controls, Troubleshooting"],
      ["Job Site", "Blueprint Reading, Estimating, Crew Supervision, Inspection Coordination, Safety Compliance"],
      ["Equipment", "480V Three-Phase, Generators, EV Chargers, Fire Alarm Systems, Low-Voltage Wiring"],
    ],
  },
};

// ---------------------------------------------------------------------------
// Shared layout builder
// ---------------------------------------------------------------------------
const PAGE_WIDTH_DXA = 12240 - convertInchesToTwip(0.65) * 2; // usable width

function sectionHeading(theme, label) {
  const text = theme.sectionCaps ? label.toUpperCase() : label;
  if (theme.sectionShaded) {
    return new Paragraph({
      shading: { type: ShadingType.CLEAR, fill: theme.sectionShadeFill },
      spacing: { before: 200, after: 100 },
      children: [
        new TextRun({
          text: "  " + text,
          font: theme.headerFont,
          bold: true,
          size: theme.sectionSize,
          color: theme.sectionShadeColor,
        }),
      ],
    });
  }
  return new Paragraph({
    spacing: { before: 200, after: 80 },
    border: {
      bottom: { style: BorderStyle.SINGLE, size: theme.headerRuleSize, color: theme.rule, space: 3 },
    },
    children: [
      new TextRun({
        text,
        font: theme.headerFont,
        bold: theme.sectionBold,
        size: theme.sectionSize,
        color: theme.accent,
        characterSpacing: theme.sectionSpacing || 0,
      }),
    ],
  });
}

function bullet(theme, text, opts = {}) {
  return new Paragraph({
    numbering: { reference: "resume-bullets", level: 0 },
    spacing: { after: opts.last ? 40 : 20 },
    children: [
      new TextRun({ text, font: theme.bodyFont, size: 21, color: theme.text }),
    ],
  });
}

function bodyLine(theme, runs, opts = {}) {
  return new Paragraph({
    spacing: { after: opts.after ?? 40 },
    alignment: opts.align,
    shading: opts.shading,
    indent: opts.indent,
    children: runs,
  });
}

function buildDoc(theme, c) {
  const children = [];

  // --- ATS badge (plain text, top-right corner trust signal) ---
  children.push(
    new Paragraph({
      alignment: AlignmentType.RIGHT,
      spacing: { after: 60 },
      children: [
        new TextRun({
          text: "  ATS-FRIENDLY  ",
          font: theme.bodyFont,
          size: 14,
          bold: true,
          color: theme.accent2 || theme.accent,
          characterSpacing: 20,
          border: { style: BorderStyle.SINGLE, size: 4, color: theme.accent2 || theme.accent, space: 2 },
        }),
      ],
    })
  );

  // --- Header: name, title, contact ---
  const headerShading = theme.headerShade
    ? { type: ShadingType.CLEAR, fill: theme.headerShade }
    : undefined;

  children.push(
    bodyLine(theme, [
      new TextRun({
        text: theme.nameCaps ? c.name.toUpperCase() : c.name,
        font: theme.headerFont,
        bold: theme.nameBold,
        size: theme.nameSize,
        color: theme.nameColor,
        characterSpacing: theme.nameCaps ? 30 : 0,
      }),
    ], { after: 40, shading: headerShading }),
    bodyLine(theme, [
      new TextRun({
        text: c.title,
        font: theme.bodyFont,
        size: 24,
        bold: false,
        color: theme.accent2 || theme.accent,
      }),
    ], { after: 60, shading: headerShading }),
    new Paragraph({
      spacing: { after: 120 },
      shading: headerShading,
      border: {
        bottom: { style: BorderStyle.SINGLE, size: theme.headerRuleSize, color: theme.rule, space: 4 },
      },
      children: [
        new TextRun({ text: c.contact, font: theme.bodyFont, size: 19, color: theme.muted }),
      ],
    })
  );

  // --- Professional Summary ---
  children.push(sectionHeading(theme, "Professional Summary"));
  children.push(
    bodyLine(theme, [
      new TextRun({ text: c.summary, font: theme.bodyFont, size: 21, color: theme.text }),
    ], { after: 60 })
  );
  c.highlights.forEach((h, i) =>
    children.push(bullet(theme, h, { last: i === c.highlights.length - 1 }))
  );

  // --- Experience ---
  children.push(sectionHeading(theme, "Experience"));
  c.roles.forEach((role) => {
    children.push(
      new Paragraph({
        spacing: { before: 60, after: 20 },
        tabStops: [{ type: TabStopType.RIGHT, position: PAGE_WIDTH_DXA }],
        children: [
          new TextRun({
            text: role.title,
            font: theme.bodyFont,
            bold: true,
            size: 22,
            color: theme.text,
          }),
          new TextRun({
            text: "\t" + role.dates,
            font: theme.bodyFont,
            size: 20,
            color: theme.muted,
          }),
        ],
      }),
      bodyLine(theme, [
        new TextRun({
          text: role.company,
          font: theme.bodyFont,
          italics: true,
          size: 21,
          color: theme.accent2 || theme.accent,
        }),
      ], { after: 30 })
    );
    role.bullets.forEach((b, i) =>
      children.push(bullet(theme, b, { last: i === role.bullets.length - 1 }))
    );
  });

  // --- Education & Certifications ---
  children.push(sectionHeading(theme, "Education & Certifications"));
  c.education.forEach((line) =>
    children.push(
      bodyLine(theme, [
        new TextRun({ text: line, font: theme.bodyFont, size: 21, color: theme.text }),
      ], { after: 30 })
    )
  );

  // Academic template: publication-list-friendly sub-block (hanging indent)
  if (c.publications) {
    children.push(
      bodyLine(theme, [
        new TextRun({
          text: "Selected Publications",
          font: theme.bodyFont,
          bold: true,
          size: 21,
          color: theme.text,
        }),
      ], { after: 30 })
    );
    c.publications.forEach((pub) =>
      children.push(
        new Paragraph({
          spacing: { after: 30 },
          indent: { left: convertInchesToTwip(0.3), hanging: convertInchesToTwip(0.3) },
          children: [
            new TextRun({ text: pub, font: theme.bodyFont, size: 19, color: theme.text }),
          ],
        })
      )
    );
  }

  // --- Skills ---
  children.push(sectionHeading(theme, "Skills"));
  c.skills.forEach(([category, list]) =>
    children.push(
      bodyLine(theme, [
        new TextRun({
          text: category + ":  ",
          font: theme.bodyFont,
          bold: true,
          size: 21,
          color: theme.text,
        }),
        new TextRun({ text: list, font: theme.bodyFont, size: 21, color: theme.text }),
      ], { after: 40 })
    )
  );

  return new Document({
    creator: "Resume Template",
    title: `${theme.name} ATS Resume Template`,
    numbering: {
      config: [
        {
          reference: "resume-bullets",
          levels: [
            {
              level: 0,
              format: LevelFormat.BULLET,
              text: "•",
              alignment: AlignmentType.LEFT,
              style: {
                paragraph: {
                  indent: { left: convertInchesToTwip(0.25), hanging: convertInchesToTwip(0.15) },
                },
                run: { color: theme.accent, font: theme.bodyFont },
              },
            },
          ],
        },
      ],
    },
    styles: {
      default: {
        document: {
          run: { font: theme.bodyFont, size: 21, color: theme.text },
        },
      },
    },
    sections: [
      {
        properties: {
          page: {
            size: { width: 12240, height: 15840 }, // US Letter
            margin: {
              top: convertInchesToTwip(0.55),
              bottom: convertInchesToTwip(0.5),
              left: convertInchesToTwip(0.65),
              right: convertInchesToTwip(0.65),
            },
          },
        },
        children,
      },
    ],
  });
}

// ---------------------------------------------------------------------------
async function main() {
  const outDir = path.join(__dirname, "dist", "docx");
  fs.mkdirSync(outDir, { recursive: true });
  for (const theme of THEMES) {
    const doc = buildDoc(theme, CONTENT[theme.id]);
    const buf = await Packer.toBuffer(doc);
    const file = path.join(outDir, `${theme.id}-ats-resume.docx`);
    fs.writeFileSync(file, buf);
    console.log("wrote", file);
  }
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
