(() => {
  function dataUrlToFile(dataUrl, filename) {
    const [meta, content] = dataUrl.split(",");
    const mime = (meta.match(/data:(.*?);base64/) || [])[1] || "image/jpeg";
    const bin = atob(content);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
    return new File([bytes], filename, { type: mime });
  }

  function buildName(name) {
    const base = (name || "avatar").replace(/\.[^.]+$/, "");
    return `${base}_cropped.jpg`;
  }

  function createCropper() {
    const modal = document.getElementById("avatar-cropper-modal");
    const backdrop = modal?.querySelector("[data-crop-backdrop]");
    const viewport = modal?.querySelector("[data-crop-viewport]");
    const image = modal?.querySelector("[data-crop-image]");
    const zoom = modal?.querySelector("[data-crop-zoom]");
    const cancelBtn = modal?.querySelector("[data-crop-cancel]");
    const confirmBtn = modal?.querySelector("[data-crop-confirm]");
    if (!modal || !viewport || !image || !zoom || !cancelBtn || !confirmBtn) return null;

    const state = {
      file: null,
      imageEl: null,
      viewportSize: 320,
      scale: 1,
      minScale: 1,
      maxScale: 5,
      x: 0,
      y: 0,
      dragging: false,
      startX: 0,
      startY: 0,
      startImgX: 0,
      startImgY: 0,
      resolve: null,
    };

    function clampPosition() {
      const scaledW = state.imageEl.naturalWidth * state.scale;
      const scaledH = state.imageEl.naturalHeight * state.scale;
      const minX = Math.min(0, state.viewportSize - scaledW);
      const minY = Math.min(0, state.viewportSize - scaledH);
      state.x = Math.max(minX, Math.min(0, state.x));
      state.y = Math.max(minY, Math.min(0, state.y));
    }

    function render() {
      image.style.width = `${state.imageEl.naturalWidth * state.scale}px`;
      image.style.height = `${state.imageEl.naturalHeight * state.scale}px`;
      image.style.transform = `translate(${state.x}px, ${state.y}px)`;
    }

    function close(result) {
      modal.hidden = true;
      document.body.style.overflow = "";
      image.src = "";
      if (state.resolve) state.resolve(result);
      state.resolve = null;
    }

    function updateScale(nextScale, anchorX = state.viewportSize / 2, anchorY = state.viewportSize / 2) {
      const prevScale = state.scale;
      state.scale = Math.max(state.minScale, Math.min(state.maxScale, nextScale));
      const ratio = state.scale / prevScale;
      state.x = anchorX - (anchorX - state.x) * ratio;
      state.y = anchorY - (anchorY - state.y) * ratio;
      clampPosition();
      render();
    }

    function open(file) {
      return new Promise((resolve) => {
        state.file = file;
        state.resolve = resolve;
        const fileReader = new FileReader();
        const img = new Image();
        img.onload = () => {
          state.imageEl = img;
          state.viewportSize = Math.max(240, Math.min(360, viewport.clientWidth || 320));
          state.minScale = Math.max(
            state.viewportSize / img.naturalWidth,
            state.viewportSize / img.naturalHeight
          );
          state.scale = state.minScale;
          state.maxScale = Math.max(state.minScale * 3, state.minScale + 2);
          state.x = (state.viewportSize - img.naturalWidth * state.scale) / 2;
          state.y = (state.viewportSize - img.naturalHeight * state.scale) / 2;
          zoom.min = String(state.minScale);
          zoom.max = String(state.maxScale);
          zoom.step = String((state.maxScale - state.minScale) / 200 || 0.01);
          zoom.value = String(state.scale);
          image.src = fileReader.result;
          modal.hidden = false;
          document.body.style.overflow = "hidden";
          clampPosition();
          render();
        };
        fileReader.onload = () => { img.src = fileReader.result; };
        fileReader.readAsDataURL(file);
      });
    }

    function exportFile() {
      const outputSize = 480;
      const ratio = outputSize / state.viewportSize;
      const canvas = document.createElement("canvas");
      canvas.width = outputSize;
      canvas.height = outputSize;
      const ctx = canvas.getContext("2d");
      ctx.drawImage(
        state.imageEl,
        state.x * ratio,
        state.y * ratio,
        state.imageEl.naturalWidth * state.scale * ratio,
        state.imageEl.naturalHeight * state.scale * ratio
      );
      return dataUrlToFile(canvas.toDataURL("image/jpeg", 0.92), buildName(state.file.name));
    }

    zoom.addEventListener("input", (e) => {
      updateScale(Number(e.target.value));
    });

    function pointerDown(clientX, clientY) {
      state.dragging = true;
      state.startX = clientX;
      state.startY = clientY;
      state.startImgX = state.x;
      state.startImgY = state.y;
    }

    function pointerMove(clientX, clientY) {
      if (!state.dragging) return;
      state.x = state.startImgX + (clientX - state.startX);
      state.y = state.startImgY + (clientY - state.startY);
      clampPosition();
      render();
    }

    viewport.addEventListener("mousedown", (e) => {
      e.preventDefault();
      pointerDown(e.clientX, e.clientY);
    });
    window.addEventListener("mousemove", (e) => pointerMove(e.clientX, e.clientY));
    window.addEventListener("mouseup", () => { state.dragging = false; });

    viewport.addEventListener("touchstart", (e) => {
      if (!e.touches[0]) return;
      pointerDown(e.touches[0].clientX, e.touches[0].clientY);
    }, { passive: true });
    window.addEventListener("touchmove", (e) => {
      if (!e.touches[0]) return;
      pointerMove(e.touches[0].clientX, e.touches[0].clientY);
    }, { passive: true });
    window.addEventListener("touchend", () => { state.dragging = false; });

    backdrop.addEventListener("click", () => close(null));
    cancelBtn.addEventListener("click", () => close(null));
    confirmBtn.addEventListener("click", () => close(exportFile()));

    return { open };
  }

  function updateSinglePreview(img, file) {
    if (!img) return;
    const url = URL.createObjectURL(file);
    img.src = url;
    img.style.display = "block";
    const placeholder = document.getElementById(`${img.id}_placeholder`) || document.getElementById("edit_avatar_placeholder");
    if (placeholder) placeholder.style.display = "none";
  }

  function initSingleInput(input, cropper) {
    const previewId = input.dataset.previewId;
    const preview = previewId ? document.getElementById(previewId) : null;
    input.addEventListener("change", async () => {
      const file = input.files?.[0];
      if (!file) return;
      const cropped = await cropper.open(file);
      const dt = new DataTransfer();
      if (cropped) dt.items.add(cropped);
      input.files = dt.files;
      if (cropped) updateSinglePreview(preview, cropped);
    });
  }

  function renderMultiList(input, listEl, cropper) {
    const files = Array.from(input.files || []);
    listEl.innerHTML = "";
    files.forEach((file, index) => {
      const row = document.createElement("div");
      row.className = "crop-file-row";

      const img = document.createElement("img");
      img.className = "crop-file-thumb";
      img.src = URL.createObjectURL(file);
      img.alt = file.name;

      const meta = document.createElement("div");
      meta.className = "crop-file-meta";
      meta.textContent = file.name;

      const actions = document.createElement("div");
      actions.className = "crop-file-actions";

      const cropBtn = document.createElement("button");
      cropBtn.type = "button";
      cropBtn.className = "btn btn-outline btn-sm";
      cropBtn.textContent = "裁剪";
      cropBtn.addEventListener("click", async () => {
        const currentFiles = Array.from(input.files || []);
        const target = currentFiles[index];
        if (!target) return;
        const cropped = await cropper.open(target);
        if (!cropped) return;
        const dt = new DataTransfer();
        currentFiles.forEach((item, idx) => dt.items.add(idx === index ? cropped : item));
        input.files = dt.files;
        renderMultiList(input, listEl, cropper);
      });

      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "btn btn-ghost btn-sm";
      removeBtn.textContent = "移除";
      removeBtn.addEventListener("click", () => {
        const currentFiles = Array.from(input.files || []);
        const dt = new DataTransfer();
        currentFiles.forEach((item, idx) => { if (idx !== index) dt.items.add(item); });
        input.files = dt.files;
        renderMultiList(input, listEl, cropper);
      });

      actions.appendChild(cropBtn);
      actions.appendChild(removeBtn);
      row.appendChild(img);
      row.appendChild(meta);
      row.appendChild(actions);
      listEl.appendChild(row);
    });
  }

  function initMultiInput(input, cropper) {
    const listId = input.dataset.previewList;
    const listEl = listId ? document.getElementById(listId) : null;
    if (!listEl) return;
    input.addEventListener("change", () => {
      renderMultiList(input, listEl, cropper);
    });
  }

  window.initAvatarCropper = function initAvatarCropper() {
    const cropper = createCropper();
    if (!cropper) return;
    document.querySelectorAll("input[type='file'][data-avatar-crop-single]").forEach((input) => {
      initSingleInput(input, cropper);
    });
    document.querySelectorAll("input[type='file'][data-avatar-crop-multi]").forEach((input) => {
      initMultiInput(input, cropper);
    });
  };
})();
