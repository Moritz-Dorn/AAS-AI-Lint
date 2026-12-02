// A tab that is not built yet: says what it will contain.
export function placeholder(id, title, step, intro, items) {
  return {
    id, title,
    render(el, { esc }) {
      el.innerHTML = `<div class="card placeholder">
        <h2>${esc(title)}</h2>
        <p>${esc(intro)}</p>
        <p class="muted">Kommt in Schritt ${step}. Geplant:</p>
        <ul>${items.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>
      </div>`;
    },
  };
}
