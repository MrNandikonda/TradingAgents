// How a rating is worded for people.
//
// The rating codes (BUY, OVERWEIGHT, HOLD, UNDERWEIGHT, SELL, or null) are
// data and never change. Their wording is a display setting the server
// publishes in meta.display (API.md, "Rating vocabulary"):
//
//   "verdict"  which side of the debate prevailed: Strong bull ... Strong bear
//   "analyst"  the engine's own terms: Buy ... Sell
//
// Every screen, announcement and export takes its words from this module, so
// nothing prints a variant of its own. js/meta.js hands over meta.display
// when the app loads; until then (and for a server that publishes none) the
// default vocabulary of counterthesis/contracts.py applies.
import { DEFAULT_RATING_VOCABULARY, RATINGS, RATING_LABELS, RATING_SCALE_NAME } from "./contracts.js";

function builtIn(vocabulary) {
  const name = RATING_LABELS[vocabulary] ? vocabulary : DEFAULT_RATING_VOCABULARY;
  const labels = {};
  for (const [code, [short, long]] of Object.entries(RATING_LABELS[name])) labels[code] = { short, long };
  return { rating_vocabulary: name, scale_name: RATING_SCALE_NAME[name], rating_labels: labels };
}

let display = builtIn(DEFAULT_RATING_VOCABULARY);

/** Take the wording from GET /api/meta (`meta.display`). Anything incomplete
 *  falls back to the built-in wording of the vocabulary it names. */
export function setRatingDisplay(next) {
  const base = builtIn(next && next.rating_vocabulary);
  const given = (next && next.rating_labels) || {};
  const labels = {};
  for (const code of [...RATINGS, "none"]) {
    const entry = given[code] || {};
    const short = typeof entry.short === "string" && entry.short.trim() ? entry.short.trim() : base.rating_labels[code].short;
    const long = typeof entry.long === "string" && entry.long.trim() ? entry.long.trim() : given[code] ? short : base.rating_labels[code].long;
    labels[code] = { short, long };
  }
  display = {
    rating_vocabulary: base.rating_vocabulary,
    scale_name: (next && typeof next.scale_name === "string" && next.scale_name.trim()) || base.scale_name,
    rating_labels: labels,
  };
}

/** "OVERWEIGHT" -> "Lean bull" (or "Overweight"). Null and unknown codes give
 *  null, so the caller decides how to say that there is no rating. */
export function ratingWord(code, form = "short") {
  const entry = typeof code === "string" ? display.rating_labels[code.toUpperCase()] : null;
  if (!entry) return null;
  return form === "long" ? entry.long : entry.short;
}

/** The wording of no rating: "No verdict", or "No verdict: read the memo". */
export function noRatingWord(form = "short") {
  const entry = display.rating_labels.none;
  return form === "long" ? entry.long : entry.short;
}

/** A rating in words, whatever it is: the code's word, or the no-rating word. */
export function ratingText(code, form = "short") {
  return ratingWord(code, form) || noRatingWord(form);
}

/** What the scale is called: "Debate verdict" or "Model rating". */
export function scaleName() {
  return display.scale_name;
}

/** The everyday noun for one outcome: "verdict" or "rating". */
export function ratingNoun() {
  return display.rating_vocabulary === "analyst" ? "rating" : "verdict";
}

/** One or two sentences that explain the scale to a reader. This is the one
 *  place outside the models' own text where the engine's terms appear. */
export function scaleExplanation() {
  const opinion = "It is a model opinion about the ticker in general, not a recommendation to buy, sell or hold anything.";
  if (display.rating_vocabulary === "analyst") {
    return `The model rating is the engine's own five-step scale, from Sell to Buy. ${opinion}`;
  }
  return `The verdict says which side of the committee's debate prevailed. Its five steps are the engine's own scale, from Sell (${display.rating_labels.SELL.short}) to Buy (${display.rating_labels.BUY.short}). ${opinion}`;
}
