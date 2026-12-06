(() => {
    const messages = document.querySelector("#token-field").dataset;
    const token = document.querySelector("#api-token");
    const notice = document.querySelector("#token-notice");
    const toggle = document.querySelector("#show-token");
    const copy = document.querySelector("#copy-token");

    function updateButtons() {
        toggle.disabled = !token.value;
        copy.disabled = !token.value;
    }

    document.querySelector("#generate-token").addEventListener("click", () => {
        const bytes = crypto.getRandomValues(new Uint8Array(32));
        token.value = btoa(String.fromCharCode(...bytes))
            .replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
        token.type = "password";
        toggle.textContent = messages.show;
        notice.textContent = messages.generated;
        updateButtons();
    });

    token.addEventListener("input", updateButtons);
    toggle.addEventListener("click", () => {
        const show = token.type === "password";
        token.type = show ? "text" : "password";
        toggle.textContent = show ? messages.hide : messages.show;
    });

    copy.addEventListener("click", async () => {
        try {
            await navigator.clipboard.writeText(token.value);
            notice.textContent = messages.copied;
        } catch {
            token.type = "text";
            toggle.textContent = messages.hide;
            token.focus();
            token.select();
            notice.textContent = messages.selected;
        }
    });

    updateButtons();
})();
