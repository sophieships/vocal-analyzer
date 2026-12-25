import { chip } from '../../../app/components/chip';
import { confirmSheet } from '../../../app/components/confirm-sheet';
import { notice } from '../../../app/components/notice';
import { el, setText } from '../../../app/shared/dom-helpers';
import { exampleVoice, record, type Clip, type Recorder } from '../kit/audio';
import { lookBack } from './look-back';
import * as model from './model';
import { change, deleteAll, load, session, skipAhead, startOwn } from './session';
import {
  actions,
  caption,
  card,
  currentView,
  field,
  heading,
  hear,
  holdRecorder,
  isRecording,
  named,
  primary,
  quiet,
  screen,
  second,
  status,
  text,
} from './ui';

const LIMIT_S = 60;
const QUESTION_LIMIT_S = 15;

const askedLine = (question: model.Question) =>
  question.from === 'starter'
    ? 'A starter question, to get the conversation going.'
    : `You left this on ${model.longDate(question.askedOn)}, ${model.howLongAgo(question.askedOn, session.today())}.`;

const answered = (count: number) =>
  count === 1 ? 'once' : count === 2 ? 'twice' : count + ' times';

const ONLY_HERE = 'The browser refused to store that. It stays until you close or reload the page.';

let settling = false;
/** Stores one change, then moves on. A second press while it is being stored does nothing. */
async function settle(apply: (talk: model.Conversation) => void, next: (news?: string) => void) {
  if (settling) return;
  settling = true;
  try {
    const outcome = await change(apply);
    if (outcome === 'gone') home('Everything was deleted in another tab. This is the example.');
    else next(outcome === 'only here' ? ONLY_HERE : undefined);
  } finally {
    settling = false;
  }
}

function home(news = '') {
  const { talk } = session;
  const { covered } = talk;
  const question = model.waiting(talk, session.today());
  const past = talk.questions.filter((item) => item.answers.length > 0);
  const count = question?.answers.length ?? 0;
  const said = status();
  screen(
    talk.example ? exampleBar() : null,
    session.stored
      ? null
      : notice({
          kind: 'warning',
          title: 'This browser is not keeping your answers',
          caption: 'They stay until you close or reload the page. A private window can cause this.',
        }),
    said,
    question
      ? card(
          heading(
            count || question.from === 'you' ? 'A question has come back' : 'A question for you'
          ),
          text(
            covered ? 'It is covered. Open it when you are somewhere private.' : question.text,
            'lt-question'
          ),
          covered ? null : caption(askedLine(question)),
          count && !covered
            ? caption(
                `You have answered it ${answered(count)}. What you said comes after your new answer.`
              )
            : null,
          actions(
            primary(covered ? 'Open it' : 'Answer it', () => ready(question)),
            quiet('Not today', () => putAway(question))
          )
        )
      : card(
          heading('Nothing is waiting today'),
          text(
            talk.questions.some((item) => !item.retired)
              ? 'The next question is on its way. You can leave another one whenever you like.'
              : 'No question is on its way. You can leave one whenever you like.'
          ),
          actions(primary('Leave a question', () => leave()))
        ),
    past.length ? pastAnswers(past, covered) : null,
    actions(
      question ? second('Leave a question', () => leave()) : null,
      quiet(covered ? 'Show my words' : 'Cover my words', () => {
        const done = covered ? 'Your words are showing.' : 'Your words are covered on this page.';
        void settle(
          (own) => {
            own.covered = !covered;
          },
          (problem) => home(problem ?? done)
        );
      }),
      talk.example ? null : quiet('Delete everything', () => void eraseAll())
    )
  );
  // Filled after it is on the page, so screen readers announce it.
  requestAnimationFrame(() => setText(said, news));
}

const exampleBar = () =>
  el('div', {
    class: 'lt-example',
    children: [
      actions(chip({ text: 'Example' }), caption('Someone ten months in. None of this is yours.')),
      actions(
        second('Start your own', () => {
          void startOwn().then(() => home('This is yours now. The example is gone.'));
        }),
        quiet('Skip ahead three months', () => {
          skipAhead(91);
          home('Three months later in the example.');
        })
      ),
    ],
  });

const pastAnswers = (past: model.Question[], covered: boolean) =>
  el('section', {
    class: 'lt-past',
    children: [
      heading('What you have said so far'),
      el('ul', {
        class: 'lt-list',
        children: past.map((item, index) => {
          const name = covered ? `Question ${index + 1}, covered` : item.text;
          const count = item.answers.length;
          return el('li', {
            class: 'np-card',
            children: [
              el('h3', { text: name }),
              caption(
                `${count} ${count === 1 ? 'answer' : 'answers'}, the latest on ${model.longDate(item.answers.at(-1)!.on)}`
              ),
              actions(
                named(
                  second('Look back', () => look(item)),
                  name
                )
              ),
            ],
          });
        }),
      }),
    ],
  });

const look = (question: model.Question, fresh?: model.Fresh, news?: string) =>
  lookBack(question.id, { home, leave: () => leave(true), remove, settle }, fresh, news);

/** Gives a question a new hidden day and remembers that the person was here. */
function sendOff(talk: model.Conversation, question: model.Question) {
  question.returnsOn = model.hiddenReturn(session.today(), Math.random());
  talk.lastVisit = session.today();
}

function putAway({ id }: model.Question) {
  void settle(
    (talk) => {
      const question = model.questionIn(talk, id);
      if (question) sendOff(talk, question);
      talk.restUntil = model.tomorrow(session.today());
    },
    (problem) => home(problem ?? 'Put away. Nothing else today.')
  );
}

/** Refusing a question never costs the answers given to it. */
function retire({ id }: model.Question) {
  void settle(
    (talk) => {
      const question = model.questionIn(talk, id);
      if (question) question.retired = true;
      talk.restUntil = model.tomorrow(session.today());
    },
    (problem) =>
      home(problem ?? 'You will not be asked that again. Any answers you gave are still here.')
  );
}

async function remove({ id }: model.Question) {
  const sure = await confirmSheet({
    title: 'Delete this question?',
    body: 'The question and every answer you gave to it will be gone. It cannot be undone.',
    confirmLabel: 'Delete it all',
  });
  if (!sure) return;
  await settle(
    (talk) => {
      talk.questions = talk.questions.filter((item) => item.id !== id);
    },
    (problem) =>
      home(problem ? 'The browser refused, so a copy is still stored. Try again.' : 'Deleted.')
  );
}

async function eraseAll() {
  const sure = await confirmSheet({
    title: 'Delete everything?',
    body: 'Every question, answer and recording kept here will be gone. It cannot be undone.',
    confirmLabel: 'Delete everything',
  });
  if (!sure) return;
  home(
    (await deleteAll())
      ? 'Everything is deleted. This is the example again.'
      : 'The browser refused, so nothing was deleted.'
  );
}

function ready(question: model.Question, noMicrophone = false) {
  const sample = () =>
    keep(question, {
      clip: exampleVoice({ hz: 172, seconds: 14, drift: -3, melody: 3, seed: 11 }),
      example: true,
    });
  screen(
    noMicrophone
      ? notice({
          kind: 'warning',
          title: 'No microphone available',
          caption: 'Allow the microphone and try again, or write your answer today.',
        })
      : null,
    card(
      heading(question.text),
      caption(askedLine(question)),
      text('Say your answer aloud, for up to a minute. Nothing is measured while you speak.'),
      actions(
        primary('Start answering', () => void listen(question)),
        second('Write it today', () => keep(question))
      ),
      question.askClip ? actions(hear('Hear yourself ask it', question.askClip)) : null
    ),
    caption('If anything hurts or feels tight, stop.'),
    actions(
      quiet('Not today', () => putAway(question)),
      quiet('Do not ask me this again', () => retire(question)),
      question.answers.length ? quiet('Look back first', () => look(question)) : null,
      session.talk.example || noMicrophone ? quiet('Use an example voice', sample) : null,
      quiet('Back', () => home())
    )
  );
}

let starting = false;
/** Opens the microphone once, however often the button is pressed while the browser asks. */
async function openMicrophone(): Promise<Recorder | undefined> {
  starting = true;
  try {
    return await record();
  } catch {
    return undefined;
  } finally {
    starting = false;
  }
}

async function listen(question: model.Question) {
  if (starting) return;
  const from = currentView();
  const live = await openMicrophone();
  if (!live) {
    if (from === currentView()) ready(question, true);
    return;
  }
  if (from !== currentView()) return void live.stop();
  const clock = caption('Take your time');
  const level = el('i');
  const finish = async () => {
    if (!isRecording(live)) return;
    holdRecorder(undefined);
    const at = currentView();
    try {
      const clip = await live.stop();
      if (at === currentView()) keep(question, { clip });
    } catch {
      home('That recording could not be read, so nothing was kept.');
    }
  };
  screen(
    card(
      el('p', { class: 'va-caption', text: 'Recording', attrs: { role: 'status' } }),
      heading(question.text),
      el('div', { class: 'lt-level', attrs: { 'aria-hidden': 'true' }, children: [level] }),
      clock,
      actions(
        primary('I am done', () => void finish()),
        quiet('Stop and throw it away', () => home('Stopped. Nothing was kept.'))
      )
    )
  );
  holdRecorder(live);
  const timer = setInterval(() => {
    if (!isRecording(live)) return clearInterval(timer);
    level.style.width = Math.round(live.level() * 100) + '%';
    if (live.elapsedS() > LIMIT_S - 10) setText(clock, 'Less than ten seconds left');
    if (live.elapsedS() >= LIMIT_S) void finish();
  }, 100);
}

/** Words first: they are what the person comes back to. Without a recording this is a written answer. */
function keep(question: model.Question, spoken?: { clip: Clip; example?: boolean }) {
  const words = field(
    spoken ? 'What did you say, in a line or two? You can leave this empty.' : 'Your answer today',
    'The way you would want to find it later'
  );
  const voice = el('input', { attrs: { type: 'checkbox' } });
  const problem = status();
  screen(
    card(
      heading(spoken ? 'Leave your words for later' : 'Write it today'),
      caption(question.text),
      spoken?.example ? caption('This is an example voice, not you.') : null,
      words.node,
      spoken
        ? el('label', {
            class: 'lt-check',
            children: [voice, el('span', { text: 'Keep my voice too. It never plays by itself.' })],
          })
        : null,
      problem,
      actions(
        primary('Keep it', () => {
          const said = words.input.value.trim();
          if (!spoken && !said) {
            setText(problem, 'Write a few words first.');
            return words.input.focus();
          }
          const answer: model.Answer = {
            id: model.newId(),
            on: session.today(),
            words: said,
            spoken: !!spoken,
            ...(voice.checked && spoken ? { clip: spoken.clip } : {}),
          };
          void settle(
            (talk) => {
              // Deleted in another tab meanwhile: the words just given are kept all the same.
              let own = model.questionIn(talk, question.id);
              if (!own) {
                own = { ...question, answers: [] };
                talk.questions.push(own);
              }
              own.answers.push(answer);
              sendOff(talk, own);
            },
            (problem) => look(question, { answerId: answer.id, clip: spoken?.clip }, problem)
          );
        }),
        quiet('Do not keep this answer', () => {
          void settle(
            (talk) => {
              const own = model.questionIn(talk, question.id);
              if (own) sendOff(talk, own);
            },
            (problem) => home(problem ?? 'Thrown away. The question will come back some day.')
          );
        })
      )
    ),
    spoken ? caption('If it hurt or felt tight, do not keep it. Rest instead.') : null
  );
}

function leave(justAnswered = false) {
  const box = field('Your question', 'Something you would be curious to hear yourself answer');
  const problem = status();
  let idea = 0;
  let asked: Clip | undefined;
  let asking: Recorder | undefined;
  const aloud = second('Ask it aloud too', () => void toggle());
  const setAloud = (label: string, news: string) => {
    setText(aloud, label);
    setText(problem, news);
  };
  async function finishAsking() {
    if (!asking || !isRecording(asking)) return;
    const live = asking;
    asking = undefined;
    holdRecorder(undefined);
    asked = await live.stop().catch(() => undefined);
    setAloud(
      'Ask it aloud again',
      asked
        ? 'Your voice is with the question. Hearing it later is a choice.'
        : 'That could not be recorded.'
    );
  }
  async function toggle() {
    if (asking) return finishAsking();
    if (starting) return;
    const from = currentView();
    const live = await openMicrophone();
    if (!live) return setText(problem, 'No microphone available. The written question is enough.');
    if (from !== currentView()) return void live.stop();
    asking = live;
    holdRecorder(live);
    setAloud('Stop recording', 'Recording your question.');
    const timer = setInterval(() => {
      if (asking !== live || !isRecording(live)) return clearInterval(timer);
      if (live.elapsedS() >= QUESTION_LIMIT_S) void finishAsking();
    }, 250);
  }
  screen(
    card(
      heading('Leave a question for a later you'),
      text(
        'It comes back some time between one week and ten months from now. The app will not say when.'
      ),
      box.node,
      problem,
      actions(
        primary('Leave it', () => {
          const words = box.input.value.trim();
          if (!words) {
            setText(problem, 'Write a question first, or borrow one.');
            return box.input.focus();
          }
          void finishAsking().then(() => {
            const now = session.today();
            const question: model.Question = {
              id: model.newId(),
              text: words,
              from: 'you',
              askedOn: now,
              returnsOn: model.hiddenReturn(now, Math.random()),
              answers: [],
              ...(asked ? { askClip: asked } : {}),
            };
            return settle(
              (talk) => void talk.questions.push(question),
              (problem) => home(problem ?? 'Left for later. You will not be reminded about it.')
            );
          });
        }),
        second('Borrow a question', () => {
          box.input.value = model.STARTERS[idea++ % model.STARTERS.length];
          setText(problem, 'Borrowed: ' + box.input.value);
        }),
        aloud,
        quiet(justAnswered ? 'Finish here' : 'Back', () => home())
      ),
      justAnswered
        ? caption('The question you just answered will come back too, on a day you will not know.')
        : null
    )
  );
}

void load().then(() => home());
