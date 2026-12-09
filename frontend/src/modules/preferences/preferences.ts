import { AuthService, Category, Preference } from '../../services/authService.js';
import { authGuard } from '../../utils/authGuard.js';
import LoaderManager from '../../utils/loader.js';
import NotificationManager from '../../utils/notifications.js';
import { initializeLogout } from '../../utils/logout.js';

const PROFILE_PATH = '/pages/profile/index.html';
const SCORES = [
    { value: 2, label: 'Not at all', accessibleLabel: 'Not interested at all' },
    { value: 4, label: 'Low', accessibleLabel: 'Not very interested' },
    { value: 6, label: 'Neutral', accessibleLabel: 'Neutral' },
    { value: 8, label: 'Interested', accessibleLabel: 'Interested' },
    { value: 10, label: 'Very', accessibleLabel: 'Very interested' },
] as const;

function renderState(title: string, description: string, retry = false): void {
    const main = document.getElementById('onboardingMain');
    if (!main) return;

    const panel = document.createElement('section');
    panel.className = 'state-panel onboarding-state';
    panel.setAttribute('role', 'status');
    const icon = document.createElement('span');
    icon.className = 'state-icon';
    icon.setAttribute('aria-hidden', 'true');
    icon.textContent = 'i';
    const heading = document.createElement('h1');
    heading.textContent = title;
    const copy = document.createElement('p');
    copy.textContent = description;
    panel.append(icon, heading, copy);

    if (retry) {
        const button = document.createElement('button');
        button.className = 'btn retry-btn';
        button.type = 'button';
        button.textContent = 'Try again';
        button.addEventListener('click', () => window.location.reload(), { once: true });
        panel.appendChild(button);
    }

    main.replaceChildren(panel);
}

function createRatingOption(categoryId: number, score: (typeof SCORES)[number]): HTMLLabelElement {
    const label = document.createElement('label');
    label.className = 'rating-option';
    const input = document.createElement('input');
    input.type = 'radio';
    input.name = `category_${categoryId}`;
    input.value = String(score.value);
    input.required = true;
    input.setAttribute('aria-label', `${score.value} — ${score.accessibleLabel}`);

    const value = document.createElement('span');
    value.className = 'rating-value';
    value.textContent = String(score.value);
    label.append(input, value);
    return label;
}

function createRatingLegend(): HTMLElement[] {
    return SCORES.map((score) => {
        const item = document.createElement('span');
        item.className = 'rating-legend-item';
        const value = document.createElement('strong');
        value.textContent = String(score.value);
        const label = document.createElement('span');
        label.textContent = score.label;
        item.append(value, label);
        return item;
    });
}

function createCategory(category: Category): HTMLFieldSetElement {
    const fieldset = document.createElement('fieldset');
    fieldset.className = 'preference-card';
    fieldset.dataset.categoryId = String(category.id);

    const legend = document.createElement('legend');
    legend.className = 'preference-title';
    legend.textContent = category.name;
    const scale = document.createElement('div');
    scale.className = 'rating-scale';
    for (const score of SCORES) scale.appendChild(createRatingOption(category.id, score));
    fieldset.append(legend, scale);
    return fieldset;
}

function initializeForm(categories: Category[]): void {
    const form = document.getElementById('preferencesForm') as HTMLFormElement | null;
    const list = document.getElementById('preferencesList');
    const ratingLegend = document.getElementById('ratingLegend');
    const progressText = document.getElementById('progressText');
    const progressBar = document.getElementById('progressBar');
    const progressFill = document.getElementById('progressFill');
    const completionHint = document.getElementById('completionHint');
    const submitButton = document.getElementById('savePreferences') as HTMLButtonElement | null;
    if (
        !form ||
        !list ||
        !ratingLegend ||
        !progressText ||
        !progressBar ||
        !progressFill ||
        !completionHint ||
        !submitButton
    )
        return;

    ratingLegend.replaceChildren(...createRatingLegend());
    list.replaceChildren(...categories.map(createCategory));
    form.hidden = false;
    let isSaving = false;

    const updateProgress = (): number => {
        const completed = form.querySelectorAll<HTMLInputElement>('input[type="radio"]:checked').length;
        const remaining = categories.length - completed;
        const percent = Math.round((completed / categories.length) * 100);
        progressText.textContent = `${completed} of ${categories.length} rated`;
        progressBar.setAttribute('aria-valuenow', String(percent));
        progressBar.setAttribute('aria-valuetext', `${completed} of ${categories.length} categories rated`);
        progressFill.style.width = `${percent}%`;
        completionHint.textContent =
            remaining === 0
                ? 'All set. You can save your preferences.'
                : `Rate ${remaining} more ${remaining === 1 ? 'category' : 'categories'} to continue.`;
        submitButton.disabled = remaining !== 0 || isSaving;
        return completed;
    };

    form.addEventListener('change', (event) => {
        const input = event.target as HTMLInputElement;
        if (input.type !== 'radio') return;
        input.closest('.preference-card')?.classList.add('is-rated');
        updateProgress();
    });

    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (isSaving || updateProgress() !== categories.length) return;

        const preferences: Preference[] = categories.map(({ id }) => {
            const selected = form.querySelector<HTMLInputElement>(`input[name="category_${id}"]:checked`);
            return { category_id: id, score: Number(selected?.value) };
        });

        isSaving = true;
        submitButton.disabled = true;
        submitButton.setAttribute('aria-busy', 'true');
        submitButton.textContent = 'Saving…';
        completionHint.textContent = 'Saving your preferences…';

        try {
            await LoaderManager.wrap(AuthService.savePreferences(preferences));
            NotificationManager.queueForNextPage('Your preferences have been saved.', 'success');
            window.location.replace(PROFILE_PATH);
        } catch {
            NotificationManager.error('We could not save your preferences. Please try again.');
            isSaving = false;
            submitButton.removeAttribute('aria-busy');
            submitButton.textContent = 'Save and continue';
            updateProgress();
        }
    });

    updateProgress();
}

async function initializeOnboarding(): Promise<void> {
    initializeLogout();
    const preferences = await authGuard('onboarding');
    if (!preferences) return;

    const categories = preferences.categories ?? [];
    if (categories.length === 0) {
        renderState(
            'No categories are available',
            'We cannot collect your preferences yet. Try again when categories are available.',
            true,
        );
        return;
    }

    initializeForm(categories);
}

document.addEventListener('DOMContentLoaded', () => void initializeOnboarding());
