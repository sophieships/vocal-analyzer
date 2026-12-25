import type { Clip, PitchPoint } from '../kit/audio';

export type Judgment = 'like' | 'different' | 'unsure';

export interface Answer {
  id: string;
  on: Date;
  words: string;
  spoken: boolean;
  /** What the person wrote back to this answer later. */
  reply?: string;
  /** Present only when the person chose to keep their voice. */
  clip?: Clip;
}

/** The answer just given. Its recording is here until the person leaves, whether or not they kept it. */
export interface Fresh {
  answerId: string;
  clip?: Clip | undefined;
}

export interface Question {
  id: string;
  text: string;
  from: 'you' | 'starter';
  askedOn: Date;
  returnsOn: Date;
  askClip?: Clip;
  answers: Answer[];
  /** The person asked not to be asked this again. Their answers stay. */
  retired?: boolean;
}

export interface Conversation {
  example: boolean;
  /** Hides the person's words on the first page until they open them. */
  covered: boolean;
  lastVisit: Date;
  /** Set by "Not today": no question is offered before this moment. */
  restUntil?: Date;
  questions: Question[];
}

const DAY_MS = 86_400_000;
export const daysFrom = (date: Date, days: number) => new Date(date.getTime() + days * DAY_MS);

export const STARTERS = [
  'What did you eat last that you would happily eat again tomorrow?',
  'Who did you last laugh with, and what about?',
  'What is outside your nearest window right now?',
  'What have you changed your mind about lately?',
  'What would you do with a free afternoon and no phone?',
];

export const newId = () => crypto.randomUUID();

/** Some day between one week and ten months away. The person is never told which. */
export const hiddenReturn = (from: Date, random: number) =>
  daysFrom(from, 7 + Math.floor(random * 294));

const starter = (text: string, today: Date, inDays: number): Question => ({
  id: newId(),
  text,
  from: 'starter',
  askedOn: today,
  returnsOn: daysFrom(today, inDays),
  answers: [],
});

/** A fresh start: one starter question is here now and the others follow, so nobody opens an empty page. */
export function emptyConversation(today: Date): Conversation {
  return {
    example: false,
    // Other people may see the screen, so the person's own words begin covered.
    covered: true,
    lastVisit: today,
    questions: STARTERS.slice(0, 3).map((text, index) => starter(text, today, index * 9)),
  };
}

export function exampleConversation(
  today: Date,
  voice: (hz: number, seed: number) => Clip
): Conversation {
  const answer = (daysAgo: number, words: string, clip?: Clip, reply?: string): Answer => ({
    id: newId(),
    on: daysFrom(today, -daysAgo),
    words,
    spoken: true,
    clip,
    reply,
  });
  return {
    example: true,
    covered: false,
    lastVisit: daysFrom(today, -12),
    questions: [
      {
        id: newId(),
        text: 'What are you looking forward to, and who will you tell first?',
        from: 'you',
        askedOn: daysFrom(today, -291),
        returnsOn: daysFrom(today, -1),
        askClip: voice(138, 3),
        answers: [
          answer(
            291,
            'The allotment, if it ever stops raining. I would tell my sister, she has the other key.',
            voice(140, 5)
          ),
          answer(
            118,
            'Nothing big. A quiet week. I did not want to tell anyone, I just wanted it to arrive.'
          ),
        ],
      },
      {
        id: newId(),
        text: 'What did you say no to this month?',
        from: 'you',
        askedOn: daysFrom(today, -160),
        returnsOn: daysFrom(today, 48),
        answers: [
          answer(160, 'The extra Saturday shift. I said it on the phone and did not explain.'),
          answer(
            37,
            'Nothing, and I noticed.',
            undefined,
            'You said no to that dinner. It counts.'
          ),
        ],
      },
      { ...starter(STARTERS[2], daysFrom(today, -60), 90) },
    ],
  };
}

export const questionIn = (conversation: Conversation, id: string) =>
  conversation.questions.find((question) => question.id === id);

const midnight = (date: Date) => new Date(date.getFullYear(), date.getMonth(), date.getDate());

/** "Not today" means nothing else today either. */
export const tomorrow = (today: Date) =>
  new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1);

/**
 * The question waiting now. The person's own questions come before starters. Someone back after
 * two quiet months gets one early instead of an empty page.
 */
export function waiting(conversation: Conversation, today: Date): Question | undefined {
  if (conversation.restUntil && today < conversation.restUntil) return undefined;
  const open = conversation.questions
    .filter((question) => !question.retired)
    .sort((a, b) => a.returnsOn.getTime() - b.returnsOn.getTime());
  const due = open.filter((question) => question.returnsOn <= today);
  const next = due.find((question) => question.from === 'you') ?? due[0];
  const longAway = today.getTime() - conversation.lastVisit.getTime() > 60 * DAY_MS;
  return next ?? (longAway ? open[0] : undefined);
}

export const longDate = (date: Date) =>
  date.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' });

export const shortDate = (date: Date) =>
  date.toLocaleDateString('en-GB', { month: 'short', year: 'numeric' });

export function howLongAgo(date: Date, today: Date): string {
  const days = Math.round((midnight(today).getTime() - midnight(date).getTime()) / DAY_MS);
  if (days < 1) return 'today';
  if (days < 14) return days + (days === 1 ? ' day ago' : ' days ago');
  if (days < 60) return 'about ' + Math.round(days / 7) + ' weeks ago';
  return 'about ' + Math.round(days / 30.4) + ' months ago';
}

export const OPENING_S = 3;

/** Seconds where the voice starts, so silence before the first word is not counted as the opening. */
export const voiceStart = (points: PitchPoint[]) =>
  points.find((point) => point.hz !== null)?.timeS ?? 0;

/** One plain sentence about two pitches. Under one semitone apart reads as about the same. */
export function pitchSentence(opening: number | null, rest: number | null): string {
  if (opening === null || rest === null) {
    return 'There was not enough voice to measure on both sides, so there is nothing to set side by side.';
  }
  const gap = Math.round(opening) - Math.round(rest);
  if (Math.abs(12 * Math.log2(opening / rest)) < 1)
    return 'Your first words and the rest sat at about the same pitch.';
  return `Your first words sat about ${Math.abs(gap)} Hz ${gap > 0 ? 'higher' : 'lower'} than the rest.`;
}
