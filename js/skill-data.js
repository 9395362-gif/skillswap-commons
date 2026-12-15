// Pure neighborhood listings data and calendar helper for SkillSwap Commons.
// No DOM access so the page UI, site-actions.js, and bridge/bridge-actions.js share one source.

export class CommonsCalendar {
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
    if (CommonsCalendar.fixedToday) {
      const [y, m, d] = CommonsCalendar.fixedToday.split("-").map(Number);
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
    const day = CommonsCalendar.SHORT_DAYS[weekday];
    const label = `${day}, ${CommonsCalendar.SHORT_MONTHS[month]} ${date}, ${year}`;
    return { iso, label, day };
  }
}

export class SkillData {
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
    "cooking",
    "languages",
    "tech",
    "music",
    "crafts",
    "arts",
    "home-repair",
    "garden",
  ];

  static CATEGORY_LABELS = {
    cycling: "Cycling",
    cooking: "Cooking & Baking",
    languages: "Languages",
    tech: "Tech & Spreadsheets",
    music: "Music",
    crafts: "Crafts & Sewing",
    arts: "Photography & Arts",
    "home-repair": "Home Repair",
    garden: "Gardening",
  };

  static LEVELS = ["beginner", "intermediate", "advanced"];

  static LEVEL_LABELS = {
    beginner: "Beginner",
    intermediate: "Intermediate",
    advanced: "Advanced",
  };

  static FORMATS = ["in-person", "online", "both"];

  static FORMAT_LABELS = {
    "in-person": "In-person",
    online: "Online",
    both: "In-person or online",
  };

  /**
   * Anonymous pre-occupied slots on seeded listings (no personal data stored).
   * Demonstrates double-booking protection without exposing any other person's record.
   */
  static SEEDED_OCCUPIED = [
    { listingId: "offer-bike-repair", slot: "Wed 18:00" },
    { listingId: "offer-sewing", slot: "Sun 15:00" },
  ];

  /**
   * 12 seeded offers + 6 seeded requests = 18 synthetic neighborhood demo listings.
   * Public display names only (first name + last initial); no home addresses or emails.
   */
  static LISTINGS = [
    // --- 12 SEEDED OFFERS ---
    {
      id: "offer-bike-repair",
      kind: "offer",
      title: "Basic Bike Tune-Up & Flat Repair",
      category: "cycling",
      level: "beginner",
      format: "in-person",
      hostName: "Maya R.",
      neighborhood: "Maple District",
      slots: ["Sat 10:00", "Wed 18:00", "Sun 11:00"],
      description: "Fix flats, true brake pads, clean and lube your drivetrain, and adjust shifting at the Maple courtyard bench.",
      tags: ["bike repair", "cycling", "flat tire", "brakes", "tune-up"],
      equipmentHint: "Bike repair stand & metric hex kit (available at Community Tool Library)",
      demoSeed: true,
    },
    {
      id: "offer-sourdough",
      kind: "offer",
      title: "Weekend Sourdough Starter & Hearth Baking",
      category: "cooking",
      level: "beginner",
      format: "in-person",
      hostName: "Tomas B.",
      neighborhood: "River Bend",
      slots: ["Sat 09:00", "Sun 14:00"],
      description: "Feed an active starter, learn stretch-and-fold fermentation, shape a boule, and score for a crisp crust.",
      tags: ["sourdough", "bread", "baking", "fermentation", "cooking"],
      equipmentHint: "Cast-iron Dutch oven & banneton kit (Community Tool Library)",
      demoSeed: true,
    },
    {
      id: "offer-mandarin",
      kind: "offer",
      title: "Everyday Mandarin Conversation Practice",
      category: "languages",
      level: "intermediate",
      format: "both",
      hostName: "Lin W.",
      neighborhood: "Oak Commons",
      slots: ["Tue 18:30", "Thu 18:30", "Sat 11:00"],
      description: "Relaxed 60-minute Mandarin conversation covering daily routines, travel, markets, and tone feedback.",
      tags: ["mandarin", "chinese", "conversation", "languages", "speaking"],
      equipmentHint: null,
      demoSeed: true,
    },
    {
      id: "offer-excel",
      kind: "offer",
      title: "Practical Excel & Household Budgeting Formulas",
      category: "tech",
      level: "beginner",
      format: "both",
      hostName: "Priya S.",
      neighborhood: "Maple District",
      slots: ["Tue 19:00", "Thu 18:00", "Sat 15:00"],
      description: "Master SUMIFS, XLOOKUP, pivot summaries, and clean monthly trackers for home or community-group budgets.",
      tags: ["excel", "spreadsheets", "formulas", "budgeting", "pivot tables"],
      equipmentHint: "Workshop laptop or portable projector (Community Tool Library)",
      demoSeed: true,
    },
    {
      id: "offer-guitar",
      kind: "offer",
      title: "Acoustic Guitar Chords & Strumming Basics",
      category: "music",
      level: "beginner",
      format: "in-person",
      hostName: "Devon K.",
      neighborhood: "Cedar Park",
      slots: ["Wed 18:30", "Sat 14:00", "Sun 11:00"],
      description: "Learn open chords, smooth transitions, basic rhythm patterns, and tuning by ear in a friendly small group.",
      tags: ["guitar", "acoustic", "chords", "music", "strumming"],
      equipmentHint: "Acoustic guitar & clip tuner kit (Community Tool Library)",
      demoSeed: true,
    },
    {
      id: "offer-sewing",
      kind: "offer",
      title: "Machine Sewing, Hemming & Visible Mending",
      category: "crafts",
      level: "beginner",
      format: "in-person",
      hostName: "Nadia H.",
      neighborhood: "Oak Commons",
      slots: ["Tue 17:30", "Sat 10:30", "Sun 15:00"],
      description: "Thread a portable machine, hem trousers cleanly, patch denim knees, and replace stubborn jacket zippers.",
      tags: ["sewing", "mending", "hemming", "zipper", "clothes repair", "crafts"],
      equipmentHint: "Heavy-duty portable sewing machine (Community Tool Library)",
      demoSeed: true,
    },
    {
      id: "offer-photography",
      kind: "offer",
      title: "Natural-Light Portrait & Camera Basics",
      category: "arts",
      level: "intermediate",
      format: "in-person",
      hostName: "Elena M.",
      neighborhood: "River Bend",
      slots: ["Sat 10:00", "Sun 16:00"],
      description: "Move off auto mode: aperture, shutter speed, ISO, window lighting, and framing portraits in the park.",
      tags: ["photography", "camera", "portraits", "aperture", "manual mode"],
      equipmentHint: "Mirrorless camera, 50mm lens & tripod kit (Community Tool Library)",
      demoSeed: true,
    },
    {
      id: "offer-plumbing",
      kind: "offer",
      title: "Home Plumbing Basics: Faucets, Traps & Shutoffs",
      category: "home-repair",
      level: "beginner",
      format: "in-person",
      hostName: "Arthur G.",
      neighborhood: "Maple District",
      slots: ["Sat 11:00", "Sun 10:00"],
      description: "Replace a dripping faucet cartridge, clear a slow sink P-trap safely, and know where shutoff valves live.",
      tags: ["plumbing", "home repair", "faucet", "sink", "drain", "diy"],
      equipmentHint: "Home plumbing wrench & drain auger kit (Community Tool Library)",
      demoSeed: true,
    },
    {
      id: "offer-python",
      kind: "offer",
      title: "Python Scripting for Everyday Automation",
      category: "tech",
      level: "intermediate",
      format: "online",
      hostName: "Kenji T.",
      neighborhood: "Online (Neighborhood)",
      slots: ["Mon 19:00", "Wed 19:00", "Fri 17:30"],
      description: "Automate CSV cleanup, rename photo batches, and parse simple text reports using Python standard libraries.",
      tags: ["python", "coding", "automation", "scripting", "csv"],
      equipmentHint: "Workshop laptop (Community Tool Library)",
      demoSeed: true,
    },
    {
      id: "offer-gardening",
      kind: "offer",
      title: "Balcony Herb Gardens & Composting Basics",
      category: "garden",
      level: "beginner",
      format: "in-person",
      hostName: "Rosa V.",
      neighborhood: "Cedar Park",
      slots: ["Sat 09:30", "Sun 09:30"],
      description: "Set up self-watering herb pots, prune perennials cleanly, test potting soil, and start odor-free kitchen compost.",
      tags: ["gardening", "herbs", "composting", "pruning", "plants"],
      equipmentHint: "Urban garden pruning & soil test kit (Community Tool Library)",
      demoSeed: true,
    },
    {
      id: "offer-pasta",
      kind: "offer",
      title: "Fresh Hand-Rolled Egg Pasta From Scratch",
      category: "cooking",
      level: "intermediate",
      format: "in-person",
      hostName: "Marco D.",
      neighborhood: "River Bend",
      slots: ["Fri 18:00", "Sat 15:00"],
      description: "Knead silky semolina-egg dough, laminate thin sheets, cut tagliatelle, and pair with two quick pantry sauces.",
      tags: ["pasta", "cooking", "italian", "dough", "kitchen"],
      equipmentHint: "Manual pasta roller & drying rack (Community Tool Library)",
      demoSeed: true,
    },
    {
      id: "offer-woodworking",
      kind: "offer",
      title: "Hand-Tool Woodworking & Chair Joint Repair",
      category: "crafts",
      level: "advanced",
      format: "in-person",
      hostName: "Owen L.",
      neighborhood: "Maple District",
      slots: ["Sat 13:30", "Sun 13:30"],
      description: "Sharpen chisels, tune a block plane, reglue wobbly mortise-and-tenon chairs, and clamp square frames.",
      tags: ["woodworking", "carpentry", "furniture repair", "chisels", "crafts"],
      equipmentHint: "Starter hand-tool woodworking kit (Community Tool Library)",
      demoSeed: true,
    },

    // --- 6 SEEDED REQUESTS ---
    {
      id: "req-bike-gears",
      kind: "request",
      title: "Looking to Learn Derailleur Indexing & Brake Cables",
      category: "cycling",
      level: "intermediate",
      format: "in-person",
      hostName: "Caleb P.",
      neighborhood: "Maple District",
      slots: ["Sat", "Wed"],
      description: "My commuter bike skips on middle gears—hoping to swap time with a neighbor who can walk me through cable tensioning.",
      tags: ["bike repair", "gears", "cycling", "brakes"],
      equipmentHint: "Bike repair stand & metric hex kit (Community Tool Library)",
      demoSeed: true,
    },
    {
      id: "req-mandarin-travel",
      kind: "request",
      title: "Want Beginner Mandarin Phrases for Family Visit",
      category: "languages",
      level: "beginner",
      format: "both",
      hostName: "Hannah C.",
      neighborhood: "Oak Commons",
      slots: ["Tue", "Thu", "Sat"],
      description: "Looking for patient practice on greetings, ordering food, and numbers; happy to trade sourdough tips or garden help.",
      tags: ["mandarin", "languages", "travel", "beginner"],
      equipmentHint: null,
      demoSeed: true,
    },
    {
      id: "req-excel-pivots",
      kind: "request",
      title: "Need Help With Excel Pivot Tables for Community Pantry",
      category: "tech",
      level: "intermediate",
      format: "online",
      hostName: "Aisha B.",
      neighborhood: "Online (Neighborhood)",
      slots: ["Tue", "Thu"],
      description: "Organizing volunteer shifts and donation counts—looking for a 1-hour walkthrough of pivot tables and clean charts.",
      tags: ["excel", "pivot tables", "spreadsheets", "tech"],
      equipmentHint: "Workshop laptop (Community Tool Library)",
      demoSeed: true,
    },
    {
      id: "req-sewing-zipper",
      kind: "request",
      title: "Want to Learn Replacing a Winter Jacket Zipper",
      category: "crafts",
      level: "beginner",
      format: "in-person",
      hostName: "Theo N.",
      neighborhood: "Cedar Park",
      slots: ["Sat", "Sun"],
      description: "Have a favorite coat with a broken slider; would love guidance using a portable sewing machine to stitch in a new zipper.",
      tags: ["sewing", "zipper", "mending", "crafts"],
      equipmentHint: "Heavy-duty portable sewing machine (Community Tool Library)",
      demoSeed: true,
    },
    {
      id: "req-guitar-fingerstyle",
      kind: "request",
      title: "Seeking Fingerstyle Acoustic Guitar Coaching",
      category: "music",
      level: "intermediate",
      format: "in-person",
      hostName: "Sora M.",
      neighborhood: "River Bend",
      slots: ["Wed", "Sun"],
      description: "Comfortable with open chords and barre chords—looking to learn Travis picking and steady thumb independence.",
      tags: ["guitar", "fingerstyle", "music", "acoustic"],
      equipmentHint: "Acoustic guitar & clip tuner kit (Community Tool Library)",
      demoSeed: true,
    },
    {
      id: "req-sourdough-crumb",
      kind: "request",
      title: "Troubleshooting Sourdough Fermentation & Shaping",
      category: "cooking",
      level: "intermediate",
      format: "in-person",
      hostName: "Gabe F.",
      neighborhood: "Oak Commons",
      slots: ["Sat", "Sun"],
      description: "My loaves taste great but come out flat—hoping a fellow baker can help me read bulk fermentation cues.",
      tags: ["sourdough", "baking", "fermentation", "bread"],
      equipmentHint: "Cast-iron Dutch oven & banneton kit (Community Tool Library)",
      demoSeed: true,
    },
  ];
}
