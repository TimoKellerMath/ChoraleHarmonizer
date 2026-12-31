/* Auswahlfeld mit Suche: ein Eingabefeld mit einem Pfeil, darunter ein Kasten mit der Liste dessen, was zu den Wörtern
   darin passt. */

export class Picker {
  /* field: das Element um alles; darin input[role=combobox], .opener (der Pfeil), .picker-box und .picker-list
     find(words): die Einträge zu den Wörtern; row(entry): eine Zeile als HTML; none: die Zeile, wenn nichts passt
     pick(entry): was mit dem gewählten geschieht; gibt es false zurück, bleibt der Kasten offen */
  constructor(field, { find, row, none, pick }) {
    Object.assign(this, { field, find, row, none, pick, offered: [], marked: -1 });
    this.input = field.querySelector('[role=combobox]');
    this.box = field.querySelector('.picker-box');
    this.list = field.querySelector('.picker-list');
    this.input.addEventListener('focus', () => this.show(true));
    this.input.addEventListener('click', () => this.show(true));
    this.input.addEventListener('input', () => { this.show(true); this.offer(); });
    this.input.addEventListener('keydown', event => this.key(event));
    field.querySelector('.opener').onclick = () => {
      if (!this.box.hidden) return this.show(false);
      this.input.focus();
      this.show(true);                             // auch, wenn das Feld den Fokus schon hatte
    };
    document.addEventListener('mousedown', event => { if (!field.contains(event.target)) this.show(false); });
    field.addEventListener('focusout', event => {
      if (event.relatedTarget && !field.contains(event.relatedTarget)) this.show(false);
    });
  }

  show(open) {
    if (open === !this.box.hidden) return;
    this.box.hidden = !open;
    this.input.setAttribute('aria-expanded', open);
    if (open) this.offer();
  }

  offer() {
    if (this.box.hidden) return;
    const words = this.input.value.trim();
    this.offered = this.find(words);
    this.marked = words && this.offered.length ? 0 : -1;
    this.list.replaceChildren(...this.offered.map((entry, i) => {
      const item = document.createElement('li');
      item.id = `${this.list.id}-${i}`;
      item.setAttribute('role', 'option');
      item.innerHTML = this.row(entry);
      item.onclick = () => this.choose(entry);
      return item;
    }));
    if (!this.offered.length) this.list.innerHTML = `<li>${this.none}</li>`;
    this.mark();
  }

  mark() {
    [...this.list.children].forEach((item, i) => item.setAttribute('aria-selected', i === this.marked));
    const item = this.list.children[this.marked];
    if (item) { item.scrollIntoView({ block: 'nearest' }); this.input.setAttribute('aria-activedescendant', item.id); }
    else this.input.removeAttribute('aria-activedescendant');
  }

  key(event) {
    if (event.key === 'Escape') return this.show(false);
    if (event.key === 'Enter') {
      event.preventDefault();                      // sonst schickt die Taste das Formular darum ab
      if (this.offered[this.marked]) this.choose(this.offered[this.marked]);
      return;
    }
    const step = { ArrowDown: 1, ArrowUp: -1, PageDown: 10, PageUp: -10 }[event.key];
    if (!step || !this.offered.length) return;
    event.preventDefault();
    this.show(true);
    this.marked = Math.max(0, Math.min(this.offered.length - 1, this.marked + step));
    this.mark();
  }

  async choose(entry) {
    if (await this.pick(entry) === false) return;
    this.input.value = '';
    this.input.blur();
    this.show(false);
  }
}
