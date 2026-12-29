// A titled row of choices of which one is chosen, as in the menus.
// `choices` is a list of [value, text].
export function choiceGroup(name, title, choices, chosen) {
  const group = document.createElement("fieldset");
  group.dataset.group = name;
  const legend = document.createElement("legend");
  legend.textContent = title;
  group.append(legend, ...choices.map(([value, text]) => {
    const input = document.createElement("input");
    Object.assign(input, { type: "radio", name, value, checked: value === chosen, className: "unseen" });
    const shown = document.createElement("span");
    shown.textContent = text;
    const label = document.createElement("label");
    label.append(input, shown);
    return label;
  }));
  return group;
}

// Show a choice that cannot be made yet, with the reason.
export function closeChoice(group, value, reason) {
  const input = group.querySelector(`[value="${value}"]`);
  input.disabled = true;
  input.nextElementSibling.append(Object.assign(document.createElement("small"), { textContent: reason }));
}
