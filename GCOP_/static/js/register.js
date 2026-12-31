/* Member registration. All steps are on one page, so moving between them needs
   no server or database. Everything is sent once, by "Save member". Answers are
   kept in this browser tab only, so a refresh doesn't lose them. */
(function () {
    const form = document.getElementById("registration");
    const stages = [...form.querySelectorAll("[data-stage]")];
    const progress = [...document.querySelectorAll(".progress li")];
    const problem = document.getElementById("problem");
    const next = document.getElementById("next");
    const previous = document.getElementById("previous");
    const STORE = "registration";
    const owner = form.dataset.user;
    let stage = 1, token, saving = false, saved = false;

    const newToken = () => Array.from(crypto.getRandomValues(new Uint8Array(12)), b => b.toString(16).padStart(2, "0")).join("");
    const value = name => form.elements[name].value;
    const inputs = root => [...root.querySelectorAll("input, select, textarea")].filter(i => i.name && i.type !== "hidden");

    /* ---- Which parts this member needs ---- */
    function toggle(id, needed) {
        const part = document.getElementById(id);
        part.hidden = part.disabled = !needed;  // disabled parts are not sent
    }

    function repeat(kind, wanted) {
        const list = document.getElementById(kind + "-list");
        const template = document.getElementById(kind + "-template").innerHTML;
        while (list.children.length < wanted) {
            const holder = document.createElement("div");
            holder.innerHTML = template.replaceAll("__n__", list.children.length + 1);
            list.append(holder.firstElementChild);
        }
        // Extra ones are kept but switched off, in case the number was a slip
        [...list.children].forEach((part, i) => { part.hidden = part.disabled = i >= wanted; });
    }

    function count(name) {
        const field = form.elements[name];
        return field.checkValidity() ? Number(field.value) || 0 : 0;
    }

    function syncParts() {
        const parents = value("parent_status");
        toggle("spouse", value("marital_status") === "married");
        toggle("father", ["Both", "Only Father"].includes(parents));
        toggle("mother", ["Both", "Only Mother"].includes(parents));
        repeat("child", count("number_of_children"));
        repeat("relative", count("number_of_survivors"));
        document.getElementById("no-relatives").hidden = !!form.querySelector('[data-stage="3"] fieldset.part:not([hidden])');
    }

    /* ---- Remember answers in this tab ---- */
    function remember() {
        if (saved) return;
        const values = {};
        inputs(form).forEach(i => {
            if (i.type === "checkbox") (values[i.name] ||= []).push(...(i.checked ? [i.value] : []));
            else values[i.name] = i.value;
        });
        try { sessionStorage.setItem(STORE, JSON.stringify({ owner, token, values })); } catch (e) {}
    }

    function restore() {
        let draft = null;
        try { draft = JSON.parse(sessionStorage.getItem(STORE)); } catch (e) {}
        if (!draft || draft.owner !== owner) { forget(); return false; }
        token = draft.token;
        const fill = () => inputs(form).forEach(i => {
            if (!(i.name in draft.values)) return;
            if (i.type === "checkbox") i.checked = draft.values[i.name].includes(i.value);
            else i.value = draft.values[i.name];
        });
        fill();
        syncParts();  // creates the child and relative boxes
        fill();
        return true;
    }

    function forget() {
        try { sessionStorage.removeItem(STORE); } catch (e) {}
    }

    /* ---- Errors ---- */
    function setError(input, message) {
        const box = input.closest(".field");
        box.querySelectorAll(".field-error").forEach(e => e.remove());
        const id = "error-" + input.name;
        inputs(box).forEach(i => {
            const about = (i.getAttribute("aria-describedby") || "").split(" ").filter(d => d && d !== id);
            if (message) { i.setAttribute("aria-invalid", "true"); about.push(id); } else i.removeAttribute("aria-invalid");
            if (about.length) i.setAttribute("aria-describedby", about.join(" ")); else i.removeAttribute("aria-describedby");
        });
        if (!message) return;
        const note = document.createElement("p");
        note.className = "field-error";
        note.id = id;
        note.textContent = message;
        box.append(note);
    }

    function showProblem(text) {
        problem.textContent = text;
        problem.hidden = !text;
    }

    function check(number) {
        const wrong = [];
        inputs(stages[number - 1]).forEach(i => {
            if (i.closest("fieldset:disabled") || i.type === "checkbox") return;
            const message = i.validity.valid ? "" : i.validity.valueMissing && !i.validity.badInput ? "This field is required." : i.validationMessage;
            setError(i, message);
            if (message) wrong.push(i);
        });
        const groups = stages[number - 1].querySelectorAll('input[name="group_name"]');
        if (groups.length) {
            const none = ![...groups].some(g => g.checked);
            setError(groups[0], none ? "Choose at least one group." : "");
            if (none) wrong.push(groups[0]);
        }
        showProblem(wrong.length ? "Some answers need fixing. They are marked below." : "");
        if (wrong.length) wrong[0].focus();
        return !wrong.length;
    }

    /* ---- Review ---- */
    function review() {
        const target = document.getElementById("review");
        target.replaceChildren();
        const add = (title, number, boxes) => {
            const card = document.createElement("section");
            card.className = "card";
            const head = document.createElement("div");
            head.className = "page-head";
            const h2 = document.createElement("h2");
            h2.textContent = title;
            const edit = document.createElement("button");
            edit.type = "button";
            edit.className = "btn secondary";
            edit.textContent = "Edit";
            edit.setAttribute("aria-label", "Edit " + title);
            edit.onclick = () => go(number);
            head.append(h2, edit);
            const list = document.createElement("dl");
            list.className = "details";
            boxes.forEach(box => {
                const dt = document.createElement("dt"), dd = document.createElement("dd");
                const label = box.querySelector("legend, label").cloneNode(true);
                label.querySelectorAll(".optional").forEach(o => o.remove());
                dt.textContent = label.textContent.trim();
                const fields = inputs(box);
                dd.textContent = fields[0].type === "checkbox"
                    ? fields.filter(f => f.checked).map(f => f.closest("label").textContent.trim()).join(", ")
                    : fields[0].tagName === "SELECT" ? fields[0].selectedOptions[0].textContent
                    : fields[0].type === "date" && fields[0].value ? new Date(fields[0].value + "T00:00").toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" })
                    : fields[0].value.trim();
                if (!dd.textContent) { dd.textContent = "Not given"; dd.className = "muted"; }
                list.append(dt, dd);
            });
            card.append(head, list);
            target.append(card);
        };
        add("Personal details", 1, stages[0].querySelectorAll(".field"));
        add("Church and family", 2, stages[1].querySelectorAll(".field"));
        stages[2].querySelectorAll("fieldset.part:not([hidden])").forEach(part =>
            add(part.querySelector("h2").textContent, 3, part.querySelectorAll(".field")));
    }

    /* ---- Moving between steps ---- */
    function show(number, focus) {
        stage = number;
        syncParts();
        if (stage === 4) review();
        stages.forEach((s, i) => { s.hidden = i + 1 !== stage; });
        progress.forEach((li, i) => {
            li.classList.toggle("done", i + 1 < stage);
            if (i + 1 === stage) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
        });
        const heading = document.getElementById("step-title");
        heading.textContent = progress[stage - 1].textContent;
        previous.hidden = stage === 1;
        next.textContent = stage === 4 ? "Save member" : "Next";
        if (focus) { heading.focus({ preventScroll: true }); scrollTo(0, 0); }
    }

    function go(number) {
        showProblem("");
        show(number, true);
        history.pushState({ stage: number }, "");
    }

    async function save() {
        for (const n of [1, 2, 3]) {
            show(n);
            if (!check(n)) return;
        }
        show(4);
        saving = true;
        next.disabled = previous.disabled = true;
        next.textContent = "Saving…";
        showProblem("");
        try {
            const body = new FormData(form);
            body.append("token", token);
            // Logging in again in another tab changes this security token
            const csrf = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
            if (csrf) body.set("csrfmiddlewaretoken", csrf[1]);
            const response = await fetch(form.action, { method: "POST", body, headers: { Accept: "application/json" } });
            if (response.redirected || response.status === 403) throw new Error("You have been logged out. Log in again in another tab, then press Save member here.");
            if (!response.ok && ![400, 409].includes(response.status)) throw new Error("The server had a problem and the member was not saved. Your answers are still here. Please try again.");
            const result = await response.json();
            if (result.url) {
                saved = true;
                forget();
                location.replace(result.url);
                return;
            }
            const wrong = Object.keys(result.errors || {}).map(name => {
                const field = form.elements[name], input = field.length && !field.tagName ? field[0] : field;
                setError(input, result.errors[name].join(" "));
                return input;
            });
            if (wrong.length) go(Number(wrong[0].closest("[data-stage]").dataset.stage));
            showProblem(result.message);
            if (wrong.length) wrong[0].focus();
        } catch (error) {
            showProblem(error instanceof TypeError ? "No connection. Your answers are still here. Check the internet, then press Save member again." : error.message);
            scrollTo(0, 0);
        } finally {
            if (!saved) {
                saving = false;
                next.disabled = previous.disabled = false;
                if (stage === 4) next.textContent = "Save member";
            }
        }
    }

    form.addEventListener("submit", event => {  // "Next", "Save member" or the Enter key
        event.preventDefault();
        if (saving || saved) return;
        if (stage === 4) save();
        else if (check(stage)) go(stage + 1);
    });
    previous.addEventListener("click", () => go(stage - 1));
    addEventListener("popstate", event => { if (!saving) { showProblem(""); show(event.state?.stage || 1, true); } });
    form.addEventListener("input", event => {
        if (event.target.closest(".field")?.querySelector(".field-error")) setError(event.target, "");
        remember();
    });
    const question = document.getElementById("clear-dialog");
    document.getElementById("restart").addEventListener("click", () => { question.returnValue = ""; question.showModal(); });
    question.addEventListener("close", () => {
        if (question.returnValue !== "clear") return;
        saved = true;
        forget();
        location.reload();
    });
    addEventListener("beforeunload", event => {
        let kept = null;
        try { kept = sessionStorage.getItem(STORE); } catch (e) {}
        if (!saved && kept) event.preventDefault();
    });

    const restored = restore();
    if (!restored) { form.reset(); token = newToken(); }
    document.getElementById("restored").hidden = !restored;
    history.replaceState({ stage: 1 }, "");
    show(1);
    form.dataset.ready = "yes";
})();
