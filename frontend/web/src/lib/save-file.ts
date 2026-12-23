/** Let the browser save a file that this page holds. */
export function saveFile(content: Blob, name: string) {
  const url = URL.createObjectURL(content);
  const link = document.createElement("a");
  link.href = url;
  // Windows allows none of these in a file name.
  link.download = name.replace(/[\\/:*?"<>|\u0000-\u001f]/g, "").trim();
  link.click();
  // Not at once, because some browsers read a large file only after the click.
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
