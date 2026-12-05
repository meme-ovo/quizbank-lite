function toggleAll(source, name) {
  document.querySelectorAll('input[name="' + name + '"]').forEach(function (el) {
    el.checked = source.checked;
  });
}

function bindImagePaste(zoneId, fileId, previewId) {
  var zone = document.getElementById(zoneId);
  if (!zone) return;
  zone.addEventListener('paste', function (e) {
    var items = e.clipboardData && e.clipboardData.items;
    if (!items) return;
    for (var i = 0; i < items.length; i++) {
      if (items[i].type.indexOf('image') !== 0) continue;
      var file = items[i].getAsFile();
      if (!file) continue;
      var dt = new DataTransfer();
      dt.items.add(file);
      document.getElementById(fileId).files = dt.files;
      var preview = document.getElementById(previewId);
      if (preview) {
        preview.src = URL.createObjectURL(file);
        preview.style.display = 'block';
      }
      zone.textContent = '已粘贴截图,点击下方按钮提交';
      e.preventDefault();
      return;
    }
  });
  zone.addEventListener('click', function () { zone.focus(); });
}

document.addEventListener('DOMContentLoaded', function () {
  bindImagePaste('importPasteZone', 'importImageFile', 'importPreview');
  bindImagePaste('matchPasteZone', 'matchImageFile', 'matchPreview');
});
