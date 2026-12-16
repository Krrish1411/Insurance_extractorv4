// ── MASTER CONSTANTS FROM EXCEL MIS ────────────────────
const EXCEL_CONSTANTS = {
  products: ["Motor", "Commercial", "Health", "SME"],
  sub_products: {
    "Motor": [
      "Motor - 2w Package",
      "Motor - 2w SA OD",
      "Motor - SA TP - 2w",
      "Motor - 4w Package",
      "Motor - 4w SA OD",
      "Motor - SA TP - 4w",
      "Motor - PA",
      "CV - 3w Gcv Package"
    ],
    "Commercial": [
      "CV - 0 - 2500 Package",
      "CV - 2501 - 3500 Package",
      "CV - 3501 - 7500 Package",
      "CV - 7501 - 12000 Package",
      "CV - 12001 - 20000 Package",
      "CV - 20001 - 40000 Package",
      "CV - 40001 - Above Package",
      "CV - 0 - 2500- Tp",
      "CV - 2501 - 3500 Tp",
      "CV - 3501 - 7500 Tp",
      "CV - 7501 - 12000 Tp",
      "CV - 12001 - 20000 Tp",
      "CV - 20001 - 40000 Tp",
      "CV - 40001 - Above Tp",
      "CV - Taxi PKG",
      "CV - Taxi -SA TP",
      "CV - 3w Gcv Package",
      "CV - 3w Gcv Tp",
      "CV - 3w Pcv - Package",
      "CV - 3w Pcv - SA Tp",
      "CV - Agre Tractor Package",
      "CV - Agre Tractor Tp",
      "CV - Maxxi - Package",
      "CV - Maxxi - SA Tp",
      "CV - Misc D Package",
      "CV - Misc D SA Tp",
      "CV- School Bus Package",
      "CV- School Bus Tp",
      "CV - Staff Bus Package",
      "CV - Staff Bus  SA Tp"
    ],
    "Motor": [
      "Motor - 4w Package",
      "Motor - SA TP - 4w",
      "Motor - 4w SA OD",
      "Motor - 2w Package",
      "Motor - SA TP - 2w",
      "Motor - 2w SA OD",
      "Motor- 4W Bundled",
      "Motor- TW Bundled",
      "Motor - PA"
    ],
    "Health": [
      "Health - Family",
      "Health - Indvidual",
      "Health - Hospital Cash",
      "Health - Medicare - Tata",
      "Health - Premier - Tata",
      "Health - Protech - Tata",
      "Health -Top up / Super Top Up",
      "Health - Travel",
      "Health - Covid",
      "Health - PA - Accedent Suraksha",
      "Health - PA - GPG / PPG",
      "Health - PA - Sanket Mochan",
      "Health - PA - Personal Accedent - Regular- Bajaj",
      "Health - PA - Accidental Guard- Tata",
      "Health - PA - Flexi - Future"
    ],
    "SME": [
      "SME - Jewellers Block",
      "SME  - Wc",
      "SME - Burglory",
      "SME - Terrissiom",
      "SME - Fire",
      "SME - Dwelling",
      "SME - GMC",
      "SME - GPA",
      "SME - Money",
      "SME - CPM",
      "SME - CAR",
      "SME - Package Cover",
      "SME - Open Marine",
      "SME - Specific Marine",
      "SME - Libillity"
    ]
  },
  all_sub_products: [
    "CV - 0 - 2500 Package",
    "CV - 2501 - 3500 Package",
    "CV - 3501 - 7500 Package",
    "CV - 7501 - 12000 Package",
    "CV - 12001 - 20000 Package",
    "CV - 20001 - 40000 Package",
    "CV - 40001 - Above Package",
    "CV - 0 - 2500- Tp",
    "CV - 2501 - 3500 Tp",
    "CV - 3501 - 7500 Tp",
    "CV - 7501 - 12000 Tp",
    "CV - 12001 - 20000 Tp",
    "CV - 20001 - 40000 Tp",
    "CV - 40001 - Above Tp",
    "CV - Taxi PKG",
    "CV - Taxi -SA TP",
    "CV - 3w Gcv Package",
    "CV - 3w Gcv Tp",
    "CV - 3w Pcv - Package",
    "CV - 3w Pcv - SA Tp",
    "CV - Agre Tractor Package",
    "CV - Agre Tractor Tp",
    "CV - Maxxi - Package",
    "CV - Maxxi - SA Tp",
    "CV - Misc D Package",
    "CV - Misc D SA Tp",
    "CV- School Bus Package",
    "CV- School Bus Tp",
    "CV - Staff Bus Package",
    "CV - Staff Bus  SA Tp",
    "Motor - 4w Package",
    "Motor - SA TP - 4w",
    "Motor - 4w SA OD",
    "Motor - 2w Package",
    "Motor - SA TP - 2w",
    "Motor - 2w SA OD",
    "Motor- 4W Bundled",
    "Motor- TW Bundled",
    "Motor - PA",
    "Health - Family",
    "Health - Indvidual",
    "Health - Hospital Cash",
    "Health - Medicare - Tata",
    "Health - Premier - Tata",
    "Health - Protech - Tata",
    "Health -Top up / Super Top Up",
    "Health - Travel",
    "Health - Covid",
    "Health - PA - Accedent Suraksha",
    "Health - PA - GPG / PPG",
    "Health - PA - Sanket Mochan",
    "Health - PA - Personal Accedent - Regular- Bajaj",
    "Health - PA - Accidental Guard- Tata",
    "Health - PA - Flexi - Future",
    "SME - Jewellers Block",
    "SME  - Wc",
    "SME - Burglory",
    "SME - Terrissiom",
    "SME - Fire",
    "SME - Dwelling",
    "SME - GMC",
    "SME - GPA",
    "SME - Money",
    "SME - CPM",
    "SME - CAR",
    "SME - Package Cover",
    "SME - Open Marine",
    "SME - Specific Marine",
    "SME - Libillity"
  ],
  banks: [
    "ABHYUDAYA BANK", "ASSOCIATE CO-OP BANK", "ALLAHABAD BANK", "AKHAND ANAND CO-OP BANK",
    "AMARNATH CO-OPRATIVE BANK LTD", "ANDHRA BANK", "AU SMALL FINANCE BANK", "AXIS BANK",
    "ADARSH CO-OP BANK", "BANDHAN BANK", "BANK OF BARODA", "BANK OF INDIA",
    "BANK OF MAHARASHTRA", "BOMBAY MERCANTILE BANK", "BARODA GUJARAT GRAMIN BANK",
    "CANARA BANK", "CASH", "CENTRAL BANK OF INDIA", "CITI BANK", "CITY UNION BANK",
    "CORPORATION BANK", "COSMOS BANK", "DCB BANK", "DENA BANK", "DENA GUJARAT GRAMIN BANK",
    "FEDRAL BANK", "HDFC BANK LTD", "ICICI BANK", "IDBI BANK", "IDFC BANK",
    "INDIAN BANK", "INDIAN OVERSEAS BANK", "INDUSLND BANK",
    "KANKARIA MANINAGAR NAGRIK SAHAKARI BANK", "THE KARNAVATI CO-OP.BANK LTD",
    "KARUR VYASYA BANK", "KARNATAKA BANK LTD", "KOTAK MAHINDRA BANK", "LAKSHMI VILAS BANK",
    "MANINAGAR CO.OP.BANK LTD", "NIDHI CO-OP BANK LIMITED", "NUTAN NAGARIK SAHAKARI BANK LTD",
    "NEW INDIA CO-OP BANK LTD", "HDFC FIRST BANK", "ORIENTAL BANK OF COMMERCE",
    "PUNJAB NATIONAL BANK LTD", "PRIME CO-OP BANK LTD", "RBL BANK",
    "SARASPUR NAGRIK CO-OP BANK LTD", "SARASWAT BANK",
    "SARVODAYA COMMERCIAL CO-OP.BANK LTD.MEHSANA", "SARDAR VALLABHBHAI SAHAKARI BANK LTD",
    "SAURASHTRA GRAMIN BANK", "SHREE KADI NAGARIK SAHAKARI BANK LTD",
    "STANDARD CHARTERED BANK", "STATE BANK OF INDIA", "SVS CO.OPERATIVE BANK LTD",
    "SURAT NATIONAL CO-OP BANK", "SOUTH INDIAN BANK", "SBPP CO-OP BANK LTD",
    "TEXTILE TRADERS CO.OP.BANK LTD", "THE AHMEDABAD DISTRICT CO OP BANK LTD",
    "THE AHMEDABAD MERCANTILE CO.OP.BANK LTD", "THE BAVLA NAGRIK SAHAKARI BANK LTD",
    "THE BHAGYODAYA CO.OP.BANK LTD", "THE BHUJ MERCANTILE CO.OP BANK LTD",
    "THE CO-OPERATIVE BANK OF RAJKOT LTD", "THE CHANASMA NAGRIK SAHAKARI BANK LTD",
    "THE GANDHINAGAR URBAN CO.OP.BANK LTD", "THE KALUPUR COMMERCIAL CO.OP BANK LTD",
    "THE KARUR VYSYA BANK LIMITED", "THE KUKARWADA  NAGARIK SAHAKARI BANK LTD",
    "THE MANSA NAGARIK SAHAKARI BANK LTD", "THE MEHSANA URBAN CO OP BANK LTD",
    "THE MODASA NAGARIK SAHAKARI BANK LIMITED", "THE NARODA NAGRIK CO.OP.BANK LTD",
    "THE NAVNIRMAN CO.OP. BANK LTD", "THE PANCHSHEEL MERCANTILE CO-OP BANK LTD",
    "RAJKOT NAGARIK SAHAKARI BANK LTD", "THE SABARKANTHA DISTRICT CENTAL CO.OP BANK",
    "THE SOCIAL CO-OPERATIVE BANK LTD.", "THE SARVODAYA SAHAKRI BANK LTD",
    "THE SARVODAYA NAGRIK SAHAKARI BANK LTD", "THE SURAT DISTRICT CO-OP BANK",
    "THE SURAT PEOPLE'S CO-OP BANK", "THE SURAT MERCANTILE CO-OP BANK",
    "THE SUTEX CO-OP BANK LTD", "THE UNITED CO OP BANK LTD", "THE VALLABH VIDYANAGAR",
    "THE VARACHHA CO-OP BANK LTD", "THE VIJAY CO OP BANK LTD", "THE TEXCO CO-OP BANK",
    "TAMILNAD MERCANTILE BANK", "TJSB SAHAKARI BANK LTD", "UCO BANK", "UNION BANK OF INDIA",
    "VIJAYA BANK", "YES BANK", "THE GUJARAT STATE CO-OP.BANK LTD",
    "THE ZOROASTRAIN CO-OP BANK", "SYNDICATE BANK", "COLOR'S MERCHANT CO OP BANK",
    "SARANGPUR CO OP BANK LTD", "THE UNION CO OPERATIVE BANK LTD"
  ],
  payment_modes: ["ONLINE", "CHEQUE", "CASH"],
  policy_types: ["Fresh", "Renewal", "Rollover", "Portability", "Endorsement"],
  tw_types: ["", "SCOOTER", "BIKE", "ELECTRIC"],
  office_remarks: ["", "WITH ADD ON", "WITH OUT ADD ON", "REFERRED", "PREFERRED", "-"]
};

// ── STATE ──────────────────────────────────────────────
let sessionId = "";
let policies = []; // list of file records
let defaultPolicyType = "Fresh";
let pendingRemoveFileId = null;
let portalActiveFileId = "";
let workstationSettings = {
  excel_mode: "single_master",
  excel_filename: "AUTO_INWARD_SHEET.xlsx",
  excel_trigger: "manual_and_close",
  keep_backups: false
};
let workbookInfo = {
  filename: "AUTO_INWARD_SHEET.xlsx",
  row_count: 0,
  updated_at: ""
};
let PORTAL_MASTERS = { companies: [], insurance_types: [], products_by_company: {}, makes: {} };

async function loadPortalMasters() {
  try {
    const [r, sr] = await Promise.all([
      fetch("/api/portal-masters"),
      fetch("/api/settings")
    ]);
    const d = await r.json();
    if (d && d.ok) {
      PORTAL_MASTERS = d;
      if (policies.length > 0 && typeof renderAllPolicies === "function") renderAllPolicies();
    }
    const sd = await sr.json();
    if (sd && sd.ok && sd.settings) {
      workstationSettings = sd.settings;
      if (sd.workbook) workbookInfo = sd.workbook;
    }
  } catch (e) {}
}
loadPortalMasters();

