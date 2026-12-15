// Pure catalog data and calendar helpers for the Community Tool Library.
// No DOM access here so both the page and bridge/bridge-actions.js can import it safely.

export class LibraryCalendar {
  /**
   * Pin today's ISO date ("YYYY-MM-DD") in tests so results are deterministic.
   */
  static fixedToday = null;

  static SHORT_DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  static SHORT_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  /**
   * Return today's date as ISO, human weekday label, and 3-letter weekday code.
   *
   * :return: Plain object with iso, label and day.
   */
  static today() {
    let year;
    let month;
    let date;
    let weekday;
    if (LibraryCalendar.fixedToday) {
      const [y, m, d] = LibraryCalendar.fixedToday.split("-").map(Number);
      const dt = new Date(Date.UTC(y, m - 1, d));
      year = dt.getUTCFullYear();
      month = dt.getUTCMonth();
      date = dt.getUTCDate();
      weekday = dt.getUTCDay();
    } else {
      const now = new Date();
      year = now.getFullYear();
      month = now.getMonth();
      date = now.getDate();
      weekday = now.getDay();
    }
    const iso = `${year}-${String(month + 1).padStart(2, "0")}-${String(date).padStart(2, "0")}`;
    const day = LibraryCalendar.SHORT_DAYS[weekday];
    const label = `${day}, ${LibraryCalendar.SHORT_MONTHS[month]} ${date}, ${year}`;
    return { iso, label, day };
  }
}

export class ToolData {
  static DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

  static DAY_LABELS = {
    Mon: "Monday",
    Tue: "Tuesday",
    Wed: "Wednesday",
    Thu: "Thursday",
    Fri: "Friday",
    Sat: "Saturday",
    Sun: "Sunday",
  };

  static CATEGORIES = [
    "cycling",
    "crafts",
    "kitchen",
    "music",
    "home-repair",
    "tech-media",
    "garden",
  ];

  static CATEGORY_LABELS = {
    cycling: "Cycling",
    crafts: "Crafts & Sewing",
    kitchen: "Kitchen & Baking",
    music: "Music",
    "home-repair": "Home Repair",
    "tech-media": "Tech & Media",
    garden: "Garden",
  };

  /**
   * Seeded demo inventory. All items and weekly reservation counts are synthetic demo data.
   */
  static TOOLS = [
    {
      id: "bike-repair-stand",
      name: "Foldable Bike Repair Stand & Hex Kit",
      category: "cycling",
      description: "Clamping work stand with metric Allen keys, tire levers, chain checker, and floor pump.",
      relatedSkills: ["bike repair", "cycling", "tune-up"],
      deposit: "$0 (free with library card)",
      loanDays: 3,
      pickupNotes: "Fits in a hatchback trunk or cargo bike; carry bag included.",
      totalCopies: 2,
      reservedByDay: { Mon: 0, Tue: 0, Wed: 1, Thu: 0, Fri: 0, Sat: 1, Sun: 2 },
    },
    {
      id: "sewing-machine-hd",
      name: "Heavy-Duty Portable Sewing Machine",
      category: "crafts",
      description: "Mechanical sewing machine with walking foot, denim needles, bobbins, and fabric shears.",
      relatedSkills: ["sewing", "mending", "hemming", "alterations"],
      deposit: "$0 (free with library card)",
      loanDays: 7,
      pickupNotes: "Hard travel case with handle; weigh-in at front desk (18 lb).",
      totalCopies: 2,
      reservedByDay: { Mon: 0, Tue: 1, Wed: 0, Thu: 0, Fri: 1, Sat: 1, Sun: 2 },
    },
    {
      id: "hd-projector-kit",
      name: "1080p Portable Projector & Tripod Screen",
      category: "tech-media",
      description: "Compact LED projector with HDMI/USB-C adapters, small speaker, and 70-inch folding screen.",
      relatedSkills: ["excel", "spreadsheets", "photography", "presentations", "workshops"],
      deposit: "$0 (free with library card)",
      loanDays: 3,
      pickupNotes: "Includes padded shoulder bag and 15 ft extension cord.",
      totalCopies: 1,
      reservedByDay: { Mon: 0, Tue: 0, Wed: 0, Thu: 1, Fri: 1, Sat: 0, Sun: 0 },
    },
    {
      id: "sourdough-baking-kit",
      name: "Cast-Iron Dutch Oven & Banneton Kit",
      category: "kitchen",
      description: "5-quart enameled Dutch oven, two proofing baskets, bread lame, and digital kitchen scale.",
      relatedSkills: ["sourdough", "baking", "bread"],
      deposit: "$0 (free with library card)",
      loanDays: 7,
      pickupNotes: "Clean and dry thoroughly before returning; parchment liners not included.",
      totalCopies: 2,
      reservedByDay: { Mon: 0, Tue: 0, Wed: 0, Thu: 1, Fri: 1, Sat: 2, Sun: 1 },
    },
    {
      id: "acoustic-guitar-kit",
      name: "Acoustic Guitar, Clip Tuner & Capo",
      category: "music",
      description: "Full-size steel-string acoustic guitar in padded gig bag with tuner, capo, and extra picks.",
      relatedSkills: ["guitar", "music", "chords", "songwriting"],
      deposit: "$0 (free with library card)",
      loanDays: 7,
      pickupNotes: "Keep away from car trunks in extreme heat or cold.",
      totalCopies: 2,
      reservedByDay: { Mon: 0, Tue: 0, Wed: 1, Thu: 0, Fri: 0, Sat: 1, Sun: 0 },
    },
    {
      id: "plumbing-wrench-kit",
      name: "Home Plumbing Wrench & Drain Auger Kit",
      category: "home-repair",
      description: "Basin wrench, slip-joint pliers, pipe wrench, PTFE tape, and 25-foot hand-crank drain snake.",
      relatedSkills: ["plumbing", "home repair", "faucet", "sink"],
      deposit: "$0 (free with library card)",
      loanDays: 3,
      pickupNotes: "Rinse and wipe auger cable dry before return.",
      totalCopies: 1,
      reservedByDay: { Mon: 0, Tue: 0, Wed: 0, Thu: 0, Fri: 0, Sat: 1, Sun: 0 },
    },
    {
      id: "mirrorless-camera-kit",
      name: "Mirrorless Camera, 50mm Lens & Tripod",
      category: "tech-media",
      description: "APS-C mirrorless camera body with 50mm prime lens, aluminum tripod, charger, and spare battery.",
      relatedSkills: ["photography", "portraits", "camera basics"],
      deposit: "$0 (free with library card)",
      loanDays: 3,
      pickupNotes: "Bring your own SD card; library wipes loaner cards on return.",
      totalCopies: 1,
      reservedByDay: { Mon: 0, Tue: 0, Wed: 0, Thu: 0, Fri: 0, Sat: 0, Sun: 1 },
    },
    {
      id: "workshop-laptop",
      name: "Spreadsheet & Study Workshop Laptop",
      category: "tech-media",
      description: "14-inch laptop preloaded with LibreOffice Calc and browser access for hands-on study sessions.",
      relatedSkills: ["excel", "spreadsheets", "coding", "budgeting", "resume"],
      deposit: "$0 (free with library card)",
      loanDays: 3,
      pickupNotes: "Guest profile resets on reboot; save your work to a USB stick or cloud.",
      totalCopies: 2,
      reservedByDay: { Mon: 0, Tue: 1, Wed: 0, Thu: 2, Fri: 0, Sat: 0, Sun: 0 },
    },
    {
      id: "soldering-multimeter-kit",
      name: "Soldering Iron & Digital Multimeter Kit",
      category: "home-repair",
      description: "Temperature-controlled soldering station, lead-free solder, brass tip cleaner, wire strippers, and multimeter.",
      relatedSkills: ["electronics", "appliance repair", "soldering"],
      deposit: "$0 (free with library card)",
      loanDays: 3,
      pickupNotes: "Allow iron to cool completely before packing into the tin.",
      totalCopies: 1,
      reservedByDay: { Mon: 0, Tue: 0, Wed: 1, Thu: 0, Fri: 0, Sat: 0, Sun: 0 },
    },
    {
      id: "pruning-garden-kit",
      name: "Urban Garden Pruning & Soil Test Kit",
      category: "garden",
      description: "Bypass pruners, folding pruning saw, trowel, soil pH/moisture meter, and canvas tote.",
      relatedSkills: ["gardening", "composting", "pruning", "container herbs"],
      deposit: "$0 (free with library card)",
      loanDays: 3,
      pickupNotes: "Brush soil off blades before drop-off.",
      totalCopies: 2,
      reservedByDay: { Mon: 0, Tue: 0, Wed: 0, Thu: 0, Fri: 0, Sat: 1, Sun: 1 },
    },
    {
      id: "pasta-roller-kit",
      name: "Manual Pasta Roller & Drying Rack",
      category: "kitchen",
      description: "Clamp-on stainless pasta machine with fettuccine/tagliolini cutter and collapsible beechwood rack.",
      relatedSkills: ["cooking", "pasta", "baking", "italian cooking"],
      deposit: "$0 (free with library card)",
      loanDays: 3,
      pickupNotes: "Brush flour off dry—never submerge the steel rollers in water.",
      totalCopies: 1,
      reservedByDay: { Mon: 0, Tue: 0, Wed: 0, Thu: 0, Fri: 1, Sat: 0, Sun: 1 },
    },
    {
      id: "woodworking-hand-kit",
      name: "Starter Hand-Tool Woodworking Kit",
      category: "crafts",
      description: "Block plane, 4-piece bevel chisel set, Japanese pull saw, combination square, and two bar clamps.",
      relatedSkills: ["woodworking", "furniture repair", "carpentry"],
      deposit: "$0 (free with library card)",
      loanDays: 3,
      pickupNotes: "Blade guards must be snapped on before transport.",
      totalCopies: 1,
      reservedByDay: { Mon: 0, Tue: 0, Wed: 0, Thu: 0, Fri: 0, Sat: 1, Sun: 1 },
    },
  ];
}
