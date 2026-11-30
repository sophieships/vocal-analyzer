module.exports = function installDialogStub(window) {
  const dialog = window.HTMLDialogElement.prototype;
  dialog.showModal = function () {
    this.open = true;
    this.querySelector('[autofocus]')?.focus();
  };
  dialog.close = function () {
    if (!this.open) return;
    this.open = false;
    this.dispatchEvent(new window.Event('close'));
  };
  dialog.requestClose = function () {
    if (this.dispatchEvent(new window.Event('cancel', { cancelable: true }))) this.close();
  };
};
