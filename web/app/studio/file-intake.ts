import {UPLOAD_ACCEPT} from '../application/upload-formats';

/**
 * How files reach Studio's analyzer: Add recording opens the hidden file input, which takes
 * several audio files at once, and a drop anywhere on the page hands its files over, with the
 * drop overlay shown while files are dragged over the page. `open` is Add recording's action,
 * for the other controls that offer it.
 */
export function bindFileIntake(parts: {button: HTMLElement; input: HTMLInputElement; overlay: HTMLElement; onFiles(files: File[]): void}) {
  const {button, input, overlay, onFiles} = parts;
  input.accept = UPLOAD_ACCEPT;
  input.multiple = true;
  const open = () => input.click();
  button.addEventListener('click', open);
  input.addEventListener('change', () => {
    if (input.files?.length) onFiles(Array.from(input.files));
    input.value = '';
  });
  document.addEventListener('dragover', event => {
    event.preventDefault();
    overlay.classList.add('active');
  });
  document.addEventListener('dragleave', event => {
    if (event.relatedTarget === null) overlay.classList.remove('active');
  });
  document.addEventListener('drop', event => {
    event.preventDefault();
    overlay.classList.remove('active');
    if (event.dataTransfer?.files.length) onFiles(Array.from(event.dataTransfer.files));
  });
  return {open};
}
