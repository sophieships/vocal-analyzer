// source=web/app/components/rating.ts
// component=Rating/Option
import figma from 'figma';

const instance = figma.selectedInstance;
const checked = instance.getEnum('Selected', { False: '', True: ' checked' });

export default {
  id: 'rating/option',
  example: figma.html`<label class="va-rating__option">
  <input class="va-rating__input" type="radio" name="rating" value="3" aria-label="3 of 5"${checked}>
  <span aria-hidden="true">3</span>
</label>`,
};
