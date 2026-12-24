/**
 * The starting position of Sunken Temple, a level by Hempuli and the only one from the real game on the site. It's shown
 * as a picture in our own drawings, and nobody can play it here. Written down from two pictures of the level on the wikis
 * of the game. tests/game.test.ts plays all the models' answers on it and compares the results with the real game.
 */
export const ID = "314level";
export const START = [
  ".. .. .. .. .. .. .. .. w. w. w. w. w. w. w.",
  ".. .. .. b. .. .. .. .. r. j. .. CR FL .. JE",
  ".. .. BA IS YO .. .. .. w. .. .. w. IS IS IS",
  ".. .. .. .. .. .. .. .. w. .. .. w. DE WI PU",
  ".. .. .. .. w. w. w. w. w. .. .. w. w. w. w.",
  ".. .. .. .. w. .. .. .. w. .. .. .. .. .. w.",
  ".. .. .. .. c. .. f. .. w. .. RO IS PU .. w.",
  "WL IS ST w. w. .. .. .. w. .. .. .. .. .. w.",
] as const;
