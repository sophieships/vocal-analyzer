// The page checks for phone-layout.spec.mjs: what is wrong with a route's page as it is laid out,
// where an action rests, and which controls Tab never reaches. Each problem names the element with
// `window.e2eName`, which defineElementNames installs.

// Sets the root text size, as a reader's browser setting does. Chromium keeps a container query's
// rem result until the container changes size, so the viewport moves by a pixel and back: the
// page then lays out as one loaded at that size.
export async function setTextSize(page, textSize) {
  await page.addStyleTag({ content: `:root { font-size: ${textSize}% !important; }` });
  const viewport = page.viewportSize();
  await page.setViewportSize({ ...viewport, width: viewport.width + 1 });
  await page.setViewportSize(viewport);
}

// Gives the page `e2eName`, which names an element in a problem: its tag, id and accessible
// label or text.
export const defineElementNames = (page) =>
  page.evaluate(() => {
    window.e2eName = (node) =>
      `${node.tagName.toLowerCase()}${node.id ? `#${node.id}` : ''}` +
      ` "${(node.getAttribute('aria-label') ?? node.textContent).trim().replace(/\s+/g, ' ').slice(0, 40)}"`;
  });

// Scrolls the action to the middle of the band the page scrolls things into (the viewport inside
// its scroll padding, which clears the fixed bars) and names what is wrong with its placement.
export const placementProblems = (action) =>
  action.evaluate((element) => {
    const name = window.e2eName;
    // Only the page scrolls, and only vertically: scrolling the action into view could also scroll
    // a sideways-scrolling bar or the page and hide where it rests.
    const start = element.getBoundingClientRect();
    const padding = getComputedStyle(document.documentElement);
    const top = parseFloat(padding.scrollPaddingTop) || 0;
    const bottom = window.innerHeight - (parseFloat(padding.scrollPaddingBottom) || 0);
    window.scrollBy({
      top: start.top + start.height / 2 - (top + bottom) / 2,
      behavior: 'instant',
    });
    const box = element.getBoundingClientRect();
    const width = document.documentElement.clientWidth;
    const problems = [];
    if (box.left < 0 || box.right > width)
      problems.push(
        `spans ${Math.round(box.left)} to ${Math.round(box.right)} px of a ${width} px viewport`
      );
    const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
    if (hit && !element.contains(hit)) {
      let cover = hit;
      while (cover.parentElement && !['sticky', 'fixed'].includes(getComputedStyle(cover).position))
        cover = cover.parentElement;
      problems.push(`is covered by ${name(cover === document.documentElement ? hit : cover)}`);
    }
    return problems;
  });

// Problems measured in the page as it is laid out: sideways scrolling, sticky bars that do not
// stack under each other, and cut-off text.
export const pageProblems = (page) =>
  page.evaluate(() => {
    const name = window.e2eName;
    const visible = (node) =>
      node.checkVisibility({ visibilityProperty: true, contentVisibilityAuto: true });
    const problems = [];
    const root = document.documentElement;
    if (root.scrollWidth > root.clientWidth) {
      // Name the elements that stick out of a parent that fits.
      const outside = (node) => node.getBoundingClientRect().right > root.clientWidth + 1;
      const culprits = [...document.body.querySelectorAll('*')]
        .filter((node) => outside(node) && !outside(node.parentElement))
        .map(name);
      problems.push(
        `the page scrolls sideways by ${root.scrollWidth - root.clientWidth} px; past its right edge: ${culprits.join(', ')}`
      );
    }

    // Halfway down the page every sticky bar is stuck; each starts where the one above it ends.
    window.scrollTo({ top: (root.scrollHeight - window.innerHeight) / 2, behavior: 'instant' });
    const bars = [...document.body.querySelectorAll('*')]
      .filter(
        (node) =>
          getComputedStyle(node).position === 'sticky' &&
          // A bar held to the foot of the window (Practice's transport) is not in this stack.
          getComputedStyle(node).top !== 'auto' &&
          visible(node) &&
          node.getBoundingClientRect().height > 0
      )
      .map((node) => ({ node, box: node.getBoundingClientRect() }))
      .sort((a, b) => a.box.top - b.box.top);
    let edge = 0;
    let above = 'the top of the viewport';
    for (const { node, box } of bars) {
      if (Math.abs(box.top - edge) > 1)
        problems.push(
          `${name(node)} is stuck at ${Math.round(box.top)} px, not at ${Math.round(edge)} px under ${above}`
        );
      edge = box.bottom;
      above = name(node);
    }

    // Controls that reach into the side padding of the page's <main>, the gutter every block keeps.
    for (const main of document.body.querySelectorAll('main')) {
      if (!visible(main)) continue;
      const box = main.getBoundingClientRect();
      const style = getComputedStyle(main);
      const left = box.left + parseFloat(style.paddingLeft);
      const right = box.right - parseFloat(style.paddingRight);
      for (const control of main.querySelectorAll(
        'a[href], button, input:not([type="hidden"]), select, summary'
      )) {
        if (!visible(control)) continue;
        const { left: start, right: end, width } = control.getBoundingClientRect();
        if (width > 1 && (start < left - 1 || end > right + 1))
          problems.push(
            `${name(control)} spans ${Math.round(start)} to ${Math.round(end)} px, outside the ${Math.round(left)} to ${Math.round(right)} px gutter`
          );
      }
    }

    // Text that its own box or an ancestor that hides overflow cuts off. Visually hidden text
    // (a 1 px box) is meant for screen readers only.
    const clips = (node) => ['hidden', 'clip'].includes(getComputedStyle(node).overflowX);
    for (const node of document.body.querySelectorAll('*')) {
      if (node.closest('svg') || !visible(node)) continue;
      if (
        ![...node.childNodes].some(
          (child) => child.nodeType === Node.TEXT_NODE && child.textContent.trim()
        )
      )
        continue;
      let ancestor = node;
      let screenReaderOnly = false;
      for (; ancestor; ancestor = ancestor.parentElement)
        if (ancestor.getBoundingClientRect().width <= 1 && clips(ancestor)) screenReaderOnly = true;
      if (screenReaderOnly) continue;
      if (clips(node) && node.scrollWidth > node.clientWidth + 1) {
        problems.push(
          `${name(node)} is cut off: ${node.scrollWidth} px of text in ${node.clientWidth} px`
        );
        continue;
      }
      const range = document.createRange();
      range.selectNodeContents(node);
      const text = range.getBoundingClientRect();
      for (
        ancestor = node.parentElement;
        ancestor && ancestor !== document.body;
        ancestor = ancestor.parentElement
      ) {
        if (!clips(ancestor)) continue;
        const box = ancestor.getBoundingClientRect();
        if (text.left < box.left - 1 || text.right > box.right + 1) {
          problems.push(`${name(node)} is cut off by ${name(ancestor)}`);
          break;
        }
      }
    }
    return problems;
  });

// Presses Tab until focus has visited every visible, enabled control and names those it never
// reached. A radio group is one stop: its checked radio, or its first one when none is checked.
export async function unreachedControls(page) {
  const count = await page.evaluate(() => {
    const candidates = document.body.querySelectorAll(
      'a[href], button, input:not([type="hidden"]), select, textarea, summary, audio[controls], video[controls], [tabindex]'
    );
    const group = (node) => [
      ...(node.form ?? document).querySelectorAll(
        `input[type="radio"][name="${CSS.escape(node.name)}"]`
      ),
    ];
    const radioStop = (node) => {
      const radios = group(node);
      return radios.find((radio) => radio.checked) ?? radios[0];
    };
    window.e2eControls = [...candidates].filter(
      (node) =>
        node.tabIndex >= 0 &&
        !node.disabled &&
        !node.closest('[inert]') &&
        node.checkVisibility({ visibilityProperty: true, contentVisibilityAuto: true }) &&
        !(node.type === 'radio' && node.name && radioStop(node) !== node)
    );
    if (!window.e2eReached)
      document.addEventListener('focusin', (event) => window.e2eReached.add(event.target), true);
    window.e2eReached = new Set();
    // Tab starts from the first control. From the end of the page, Firefox moves focus into the
    // browser's own interface and does not come back.
    window.e2eControls[0].focus();
    return window.e2eControls.length;
  });
  // Native media controls take several stops each.
  for (let press = 0; press < count * 3 + 10; press += 1) {
    await page.keyboard.press('Tab');
    if (
      await page.evaluate(() =>
        window.e2eControls.every((control) => window.e2eReached.has(control))
      )
    )
      break;
  }
  return page.evaluate(() =>
    window.e2eControls.filter((control) => !window.e2eReached.has(control)).map(window.e2eName)
  );
}
