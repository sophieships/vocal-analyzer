// Drives Practice's choice chips the way a person does: open the chip's sheet, press an option.
// Shared by the jsdom flow fixture and the node test fixture.

export async function chooseOption(window, chip, label, click) {
  await click(chip.root.querySelector("button"));
  const option = [...window.document.querySelectorAll(".va-sheet .va-seg button")]
    .find((button) => button.textContent === label);
  if (!option) throw new Error(`no "${label}" option in the open sheet`);
  await click(option);
}
