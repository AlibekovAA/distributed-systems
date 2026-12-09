import { createEmptyStateIcon } from './stateIcon.js';

type StatePanelAction =
    | { kind: 'button'; label: string; className: string; onClick: () => void }
    | { kind: 'link'; label: string; className: string; href: string };

interface StatePanelOptions {
    type: 'empty' | 'error';
    title: string;
    description: string;
    action?: StatePanelAction;
}

export function createStatePanel({ type, title, description, action }: StatePanelOptions): HTMLElement {
    const panel = document.createElement('div');
    panel.className = 'state-panel';
    panel.setAttribute('role', type === 'error' ? 'alert' : 'status');

    const icon = type === 'empty' ? createEmptyStateIcon() : document.createElement('div');
    if (type === 'error') {
        icon.className = 'state-icon';
        icon.setAttribute('aria-hidden', 'true');
        icon.textContent = '!';
    }

    const heading = document.createElement('h2');
    heading.textContent = title;

    const copy = document.createElement('p');
    copy.textContent = description;

    panel.append(icon, heading, copy);
    if (action?.kind === 'button') {
        const button = document.createElement('button');
        button.className = action.className;
        button.type = 'button';
        button.textContent = action.label;
        button.addEventListener('click', action.onClick, { once: true });
        panel.appendChild(button);
    } else if (action?.kind === 'link') {
        const link = document.createElement('a');
        link.href = action.href;
        link.className = action.className;
        link.textContent = action.label;
        panel.appendChild(link);
    }

    return panel;
}
