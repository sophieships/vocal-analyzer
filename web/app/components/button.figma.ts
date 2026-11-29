// source=web/app/components/button.ts
// component=Button
import figma from 'figma';

const instance = figma.selectedInstance;
const label = JSON.stringify(instance.getString('Label'));
const style = instance.getEnum('Style', { Primary: 'primary', Secondary: 'secondary', Quiet: 'quiet', Icon: 'icon' });
const dense = instance.getEnum('Size', { Default: false, Dense: true });
const state = instance.getEnum('State', { Default: 'default', Disabled: 'disabled', Focus: 'focus' });
const swap = instance.getBoolean('Show icon') ? instance.getInstanceSwap('Icon') : null;
const connected = swap?.type === 'INSTANCE' && swap.hasCodeConnect() ? swap.executeTemplate() : null;
const name = connected?.metadata?.props?.name;
const iconName = name ? JSON.stringify(name) : 'iconName';

const iconControl = swap ? figma.code`iconButton(${iconName}, ${label})`
  : figma.code`el("button", { class: "va-btn va-btn--icon", attrs: { type: "button", "aria-label": ${label} } })`;
const control = style === 'icon' ? iconControl
  : figma.code`button({ label: ${label}, kind: "${style}", dense: ${dense}, disabled: ${state === 'disabled'} })`;
const icon = swap && style !== 'icon' ? figma.code`\ncontrol.prepend(icon(${iconName}));` : '';
const disabled = style === 'icon' && state === 'disabled' ? figma.code`\ncontrol.disabled = true;` : '';
const focus = state === 'focus' ? figma.code`\ncontainer.append(control);\ncontrol.focus();` : '';

export default {
  id: 'button',
  example: figma.code`const control = ${control};${icon}${disabled}${focus}`,
};
