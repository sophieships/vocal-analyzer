// source=web/app/components/rating.ts
// component=Rating
import figma from 'figma';

export default {
  id: 'rating',
  example: figma.code`rating({
  question: "How close did that sound to the voice you're building?",
  low: "Far from it",
  high: "Very close",
  onRate,
}).root`,
};
