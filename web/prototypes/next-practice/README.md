# Prototype: a conversation with yourself

A prototype, not part of the app and not for merging. Questions you left for yourself come back
weeks or months later. You answer aloud with no gauge, then see what you said last time. Checking
the pitch of your first words is optional, and comes after you say how they sounded to you.

Run it from the repository root after `make web-install`:

```sh
npm run fonts
npx vite --config web/prototypes/next-practice/vite.config.ts
```

Open the address it prints, followed by `answer-yourself/`. It opens on example data. **Skip ahead
three months** shows a question returning, and **Start your own** begins an empty conversation kept
only in that browser.

It uses the app's components, tokens and pitch core. The example voices are synthetic. Nobody has
tested whether this helps anyone practice.
