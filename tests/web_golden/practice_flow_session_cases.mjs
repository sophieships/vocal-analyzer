// Guided session cases for practice_flow.mjs: entering today's session, the session header and
// its Stepper, the session sheet's stages and Switch to free practice, and how a take locks and
// advances the stages. practice_flow.mjs runs them with its own cases;
// tests/test_web/test_practice_flow_js.py asserts on them.

import {
  boot,
  drain,
  guidedBodies,
  lastRecord,
  sessionHeaderView,
  shown,
  text,
} from './practice_flow_fixture.mjs';

// Opens the session sheet from the session header: each stage row as [marker, name, caption,
// state], the rows themselves, and Switch to free practice.
async function openSessionSheet(ctx, opener = ctx.ui.sessionHeader.open) {
  await ctx.click(opener);
  const sheet = ctx.window.document.querySelector('.va-session-sheet');
  const rows = [...sheet.querySelectorAll('.va-session-sheet__stage')];
  return {
    sheet,
    rows,
    text: rows.map((row) => [
      row.children[0].textContent,
      ...[...row.children[1].children].map((node) => node.textContent),
      row.children[2].textContent,
    ]),
    free: [...sheet.querySelectorAll('button')].find(
      (node) => node.textContent === 'Switch to free practice'
    ),
  };
}

export const SESSION_CASES = {
  async guided_ladder_navigation() {
    const ctx = await boot({ bodies: guidedBodies() });
    const view = () => ({
      selectShown: shown(ctx.ui.exerciseSelect),
      sessionShown: !ctx.ui.sessionBlock.hidden,
      ...sessionHeaderView(ctx.ui.sessionHeader),
      caption: ctx.ui.stageCaption.hidden ? null : text(ctx.ui.stageCaption),
      exercise: ctx.state.exercise,
      entryShown: !ctx.ui.sessionEntryBtn.hidden,
      entryDisabled: ctx.ui.sessionEntryBtn.disabled,
      entry: text(ctx.ui.sessionEntryBtn),
      context:
        shown(ctx.ui.sessionContext) && !ctx.ui.sessionContext.hidden
          ? text(ctx.ui.sessionContext)
          : null,
    });
    const free = view();
    await ctx.click(ctx.ui.sessionEntryBtn);
    const entered = view();
    let sheet = await openSessionSheet(ctx);
    const opened = {
      name: sheet.sheet.getAttribute('aria-label'),
      paragraphs: [...sheet.sheet.querySelectorAll('h2, p:not([hidden])')].map(
        (node) => node.textContent
      ),
      rows: sheet.text,
      current: sheet.rows.map((row) => row.parentElement.getAttribute('aria-current')),
      disabled: sheet.rows.map((row) => row.disabled).concat(sheet.free.disabled),
    };
    await ctx.click(sheet.rows[1]);
    const second = {
      ...view(),
      sheetClosed: !ctx.window.document.querySelector('.va-session-sheet'),
    };
    sheet = await openSessionSheet(ctx);
    await ctx.click(sheet.rows[0]);
    const first = view();
    sheet = await openSessionSheet(ctx);
    await ctx.click(sheet.free);
    const exited = view();
    await ctx.click(ctx.ui.sessionEntryBtn);
    sheet = await openSessionSheet(ctx);
    await ctx.click(sheet.rows[2]);
    const carryover = {
      ...view(),
      lock: ctx.ui.stageLock.hidden
        ? null
        : [text(ctx.ui.stageLock), ctx.ui.stageLock.getAttribute('role')],
    };
    sheet = await openSessionSheet(ctx);
    await ctx.click(sheet.rows[0]);
    await ctx.pick('carryover-prompt'); // diverges from the active rung
    const divergentPick = view();
    return { free, entered, opened, second, first, exited, carryover, divergentPick };
  },

  async guided_ladder_take_lifecycle() {
    const ctx = await boot({ bodies: guidedBodies() });
    // The stage the Stepper marks current, as its label reads.
    const label = () =>
      text(ctx.ui.sessionHeader.root.querySelector('[aria-current="step"] .va-stepper__label'));
    const locks = async () => {
      const sheet = await openSessionSheet(ctx);
      const locked = {
        rows: sheet.rows.every((row) => row.disabled),
        free: sheet.free.disabled,
        note: text(sheet.sheet.querySelector('.va-sheet > p:last-child')),
      };
      sheet.rows[1].disabled = false; // a click that reaches the handler anyway
      await ctx.click(sheet.rows[1]);
      return locked;
    };
    await ctx.click(ctx.ui.sessionEntryBtn);
    await ctx.startTake();
    await ctx.sing([180, 180, 180, 180, 180]);
    ctx.clock.now += 48_000;
    await ctx.sing([180]);
    const slot = ctx.window.document.querySelector('.va-header__slot .va-session-header');
    const running = {
      header: sessionHeaderView(ctx.ui.sessionHeader),
      slot: slot === ctx.ui.runningSessionHeader.root,
      slotLine: sessionHeaderView(ctx.ui.runningSessionHeader).line,
      ...(await locks()),
      labelAfterLockedClick: label(),
    };
    ctx.clock.now += 10_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped('job-1');
    await drain();
    const recapLocked = {
      ...(await locks()),
      saveHintShown: shown(ctx.ui.saveHint),
      header: sessionHeaderView(ctx.ui.sessionHeader).line,
    };
    const labelAfterLockedClick = label();
    await ctx.pick('carryover-prompt'); // a pick while the recap decision pends
    const labelAfterRecapPick = label();
    await ctx.click(ctx.ui.saveBtn);
    const record = lastRecord(ctx);
    const afterSave = label();
    const afterSaveHeader = sessionHeaderView(ctx.ui.sessionHeader);
    // An empty take (no voiced audio) is discarded on its own and keeps the rung.
    await ctx.startTake();
    ctx.clock.now += 3_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped('job-2');
    await drain();
    const emptySaveShown = shown(ctx.ui.saveBtn);
    const afterEmptyDiscard = label();
    // Discarding a real take keeps the rung, so the user can do it again.
    await ctx.takeToRecap({ jobId: 'job-3', seconds: 10, f0s: [200, 200, 200, 200, 200] });
    await ctx.discard();
    const afterRealDiscard = label();
    // The next saved take moves on from the rung the discards kept.
    await ctx.takeToRecap({ jobId: 'job-7', seconds: 10, f0s: [200, 200, 200, 200, 200] });
    await ctx.click(ctx.ui.saveBtn);
    const afterSaveAfterDiscards = label();
    // Finish the last rung.
    await ctx.takeToRecap({ jobId: 'job-4', seconds: 10, f0s: [200, 200, 200, 200, 200] });
    await ctx.click(ctx.ui.saveBtn);
    const context = text(ctx.ui.sessionContext);
    const completeHeader = sessionHeaderView(ctx.ui.sessionHeader);
    const sheet = await openSessionSheet(ctx);
    const completeRows = sheet.text;
    await ctx.click(sheet.free);
    return {
      running,
      recapLocked,
      labelAfterLockedClick,
      labelAfterRecapPick,
      afterSave,
      afterSaveHeader,
      record: {
        stage_kind: record.stage_kind,
        plan_id: record.plan_id,
        exercise_id: record.exercise_id,
        self_rating: record.self_rating,
      },
      emptySaveShown,
      afterEmptyDiscard,
      afterRealDiscard,
      afterSaveAfterDiscards,
      completeContext: context,
      completeHeader,
      completeRows,
      completeEntry: text(ctx.ui.sessionEntryBtn),
    };
  },

  async guided_take_switch_to_free() {
    const ctx = await boot({ bodies: guidedBodies() });
    const { ui } = ctx;
    const freePractice = () => ({
      exercise: text(ui.exerciseTitle),
      progress: text(ui.sessionEntryBtn),
      ready: shown(ui.exerciseSelect) && ui.transportBtn.getAttribute('aria-disabled') !== 'true',
      recap: shown(ui.recapPanel),
    });
    await ctx.click(ui.sessionEntryBtn);
    const outcomes = {};
    for (const outcome of ['saved', 'discarded']) {
      await ctx.startTake();
      await ctx.sing([180, 180, 180, 180, 180]);
      ctx.clock.now += 8_000;
      const opener = outcome === 'saved' ? ui.runningSessionHeader.open : ui.sessionHeader.open;
      const { free, sheet } = await openSessionSheet(ctx, opener);
      await ctx.click(free);
      const stoppingSheet = await openSessionSheet(ctx);
      const stopping = {
        closedSheet: !sheet.isConnected,
        stops: ctx.client.stops,
        canSwitch: !stoppingSheet.free.disabled,
      };
      stoppingSheet.sheet.dispatchEvent(new ctx.window.Event('cancel', { cancelable: true }));
      ctx.clock.now += 5_000;
      ctx.client.cb.onStopped(outcome === 'saved' ? 'job-1' : 'job-2');
      await drain();
      const recap = {
        visible: shown(ui.recapPanel),
        focused: ctx.window.document.activeElement === ui.recapPanel,
        exercise: text(ui.summaryHeadline),
        next: text(ui.saveHint),
      };
      if (outcome === 'saved') await ctx.click(ui.saveBtn);
      else await ctx.discard();
      outcomes[outcome] = { stopping, recap, free: freePractice() };
      await ctx.click(ui.sessionEntryBtn);
    }
    return {
      ...outcomes,
      record: lastRecord(ctx),
      deleted: ctx.callsOf('deleteSession'),
      resumed: text(ui.exerciseTitle),
    };
  },
};
