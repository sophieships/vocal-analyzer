import { confirmSheet } from '../../../app/components/confirm-sheet';
import { segmented } from '../../../app/components/segmented';
import { select } from '../../../app/components/select';
import { el } from '../../../app/shared/dom-helpers';
import { judge } from './ear';
import * as model from './model';
import { change, session } from './session';
import {
  actions,
  caption,
  card,
  field,
  heading,
  hear,
  named,
  primary,
  quiet,
  screen,
  second,
  status,
  text,
} from './ui';

interface Ways {
  home(this: void, news?: string): void;
  leave(this: void): void;
  remove(this: void, question: model.Question): Promise<void>;
  settle(
    this: void,
    apply: (talk: model.Conversation) => void,
    next: (problem?: string) => void
  ): Promise<void>;
}

/** The conversation: one earlier answer beside the newest, and a line back to the earlier self. */
export function lookBack(
  questionId: string,
  ways: Ways,
  fresh?: model.Fresh,
  news = '',
  shownId?: string
) {
  const question = model.questionIn(session.talk, questionId);
  const newest = question?.answers.at(-1);
  if (!question || !newest) return ways.home('That was the last answer to this question.');
  const earlier = question.answers.slice(0, -1);
  const left = earlier.find((answer) => answer.id === shownId) ?? earlier.at(-1);
  const justNow = question.answers.find((answer) => answer.id === fresh?.answerId);
  const redraw = (problem = '', id = shownId) => lookBack(questionId, ways, fresh, problem, id);

  async function removeAnswer({ id }: model.Answer) {
    const sure = await confirmSheet({
      title: 'Delete this answer?',
      body: 'The words and any voice kept with them will be gone.',
      confirmLabel: 'Delete',
    });
    if (!sure) return;
    await ways.settle(
      (talk) => {
        const own = model.questionIn(talk, questionId);
        if (own) own.answers = own.answers.filter((answer) => answer.id !== id);
      },
      (problem) =>
        redraw(problem ? 'The browser refused, so a copy is still stored. Try again.' : 'Deleted.')
    );
  }

  const side = (answer: model.Answer, now: boolean) => {
    const date = model.longDate(answer.on);
    const today = answer === justNow;
    return el('article', {
      class: 'lt-side' + (now ? ' lt-side--now' : ''),
      children: [
        el('h3', { text: today ? 'Today' : date }),
        today ? null : caption(model.howLongAgo(answer.on, session.today())),
        text(answer.words || 'You answered aloud and wrote no words.', 'lt-words'),
        answer.reply ? text('You wrote back: ' + answer.reply, 'lt-reply') : null,
        actions(
          answer.clip ? named(hear('Hear it', answer.clip), date) : null,
          named(
            quiet('Delete', () => void removeAnswer(answer)),
            'the answer from ' + date
          )
        ),
      ],
    });
  };

  const said = status();
  const clip = justNow ? fresh?.clip : undefined;
  screen(
    heading(question.text),
    said,
    left && earlier.length > 1 ? picker(earlier, left, (id) => redraw('', id)) : null,
    el('div', {
      class: 'lt-pair',
      children: [left ? side(left, false) : null, side(newest, true)],
    }),
    left || question.retired
      ? null
      : caption(
          'This is your first answer. When the question returns, the next one will sit beside it.'
        ),
    justNow
      ? actions(
          primary('Finish here', () => ways.home('Kept. This question will come back some day.')),
          second('Leave a question', ways.leave)
        )
      : actions(primary('Back', () => ways.home())),
    justNow
      ? caption(
          'If you like, ask someone else this question today. You have already answered it once.'
        )
      : null,
    left
      ? replyCard(questionId, left, (problem) => redraw(problem ?? 'Added.', left.id), ways)
      : null,
    clip
      ? card(
          text(
            'Curious how you began? Say how your first words sounded to you, then see their pitch.'
          ),
          actions(second('Check my first words', () => void judge(clip, () => redraw())))
        )
      : null,
    actions(
      quiet(question.retired ? 'Let this question come back' : 'Do not ask me this again', () => {
        const retired = !question.retired;
        void ways.settle(
          (talk) => {
            const own = model.questionIn(talk, questionId);
            if (own) own.retired = retired;
          },
          (problem) =>
            redraw(problem ?? (retired ? 'You will not be asked this again.' : 'It may come back.'))
        );
      }),
      quiet('Delete this question', () => void ways.remove(question))
    )
  );
  requestAnimationFrame(() => {
    said.textContent = news;
  });
}

/** Chooses which earlier answer to show, and keeps the keyboard where it was. */
function picker(earlier: model.Answer[], left: model.Answer, show: (id: string) => void) {
  const label = 'Earlier answer to show';
  if (earlier.length > 4) {
    return select({
      label,
      options: earlier.map((answer) => ({ value: answer.id, label: model.longDate(answer.on) })),
      value: left.id,
      onChange: (id) => {
        show(id);
        document.querySelector<HTMLElement>('main .va-select')?.focus();
      },
    }).root;
  }
  return segmented({
    label,
    options: earlier.map((answer) => ({ value: answer.id, label: model.shortDate(answer.on) })),
    value: left.id,
    onChange: (id) => {
      show(id);
      document.querySelector<HTMLElement>('main .va-seg__btn[aria-pressed="true"]')?.focus();
    },
  });
}

function replyCard(
  questionId: string,
  answer: model.Answer,
  done: (problem?: string) => void,
  ways: Ways
) {
  const back = field(`Write back to yourself on ${model.longDate(answer.on)}, if you want to`);
  back.input.value = answer.reply ?? '';
  const write = (talk: model.Conversation) => {
    const own = model
      .questionIn(talk, questionId)
      ?.answers.find((candidate) => candidate.id === answer.id);
    const line = back.input.value.trim();
    if (own && line) own.reply = line;
    else if (own) delete own.reply;
  };
  // Leaving the field keeps the line, so choosing another button never loses it.
  back.input.addEventListener('change', () => void change(write));
  return card(back.node, actions(second('Add this line', () => void ways.settle(write, done))));
}
