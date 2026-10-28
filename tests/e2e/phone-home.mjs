// Home's checks for phone-layout.spec.mjs: the headline's standings and their controls (#1081).
// `window.e2eName`, which names an element in a problem, is installed by defineElementNames in
// phone-page.mjs.

// Each standing fits the page and its value is not cut off at any text size, and every control in
// the headline and the Reference ranges switch at the foot is 44 x 44 px to press.
export const homeStandingsProblems = page => page.evaluate(() => {
  const name = window.e2eName;
  const problems = [];
  const width = document.documentElement.clientWidth;
  const standings = [...document.querySelectorAll('#home-view .va-standing')];
  if (standings.length !== 3) problems.push(`${standings.length} standings, not 3`);
  for (const standing of standings) {
    const box = standing.getBoundingClientRect();
    if (box.left < 0 || box.right > width) problems.push(`${name(standing)} spans ${Math.round(box.left)} to ${Math.round(box.right)} px`);
    const value = standing.querySelector('.bs-value');
    if (value.scrollWidth > value.clientWidth + 1) problems.push(`${name(value)} is cut off`);
  }
  const controls = document.querySelectorAll('#home-view [data-block="hero"] :is(a[href], button), #home-view .va-references--foot button');
  for (const control of controls) {
    if (!control.checkVisibility()) continue;
    control.scrollIntoView({ block: 'center', behavior: 'instant' });
    const box = control.getBoundingClientRect();
    const x = box.left + box.width / 2;
    const y = box.top + box.height / 2;
    // The press area: 22 px each side of the centre lands on the control.
    const missed = [[x - 21.5, y], [x + 21.5, y], [x, y - 21.5], [x, y + 21.5]]
      .some(([px, py]) => !control.contains(document.elementFromPoint(px, py)));
    if (missed) problems.push(`${name(control)} is pressable on less than 44 x 44 px`);
  }
  return problems;
});
