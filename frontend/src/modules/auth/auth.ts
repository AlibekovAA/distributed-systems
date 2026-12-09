import { AuthService } from '../../services/authService.js';
import NotificationManager from '../../utils/notifications.js';
import LoaderManager from '../../utils/loader.js';

const handleError = (error: unknown) =>
    NotificationManager.error(error instanceof Error ? error.message : 'An unknown error occurred');

const validateEmail = (email: string): boolean => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);

const validateFormInput = (input: HTMLInputElement) => {
    if (input.type === 'email') input.classList.toggle('invalid', !validateEmail(input.value));
};

const validateAuthFields = (form: HTMLFormElement, fields: string[]): Record<string, string> | null => {
    const values: Record<string, string> = {};
    for (const name of fields) {
        const input = form[name] as HTMLInputElement;
        if (!input?.value.trim()) {
            NotificationManager.error('This field is required.');
            input.focus();
            return null;
        }
        values[name] = input.value;
    }
    return values;
};

const EXIT_DURATION = 120;
const ENTER_DURATION = 220;
const ENTER_DELAY = EXIT_DURATION;
const SWITCH_EASING = 'cubic-bezier(0.22, 1, 0.36, 1)';

type AuthFormName = 'login' | 'register';

const getFormHeight = (form: HTMLFormElement): number => Math.ceil(form.scrollHeight);

const getTranslateY = (transform: string): string => (transform === 'none' ? 'translateY(0)' : transform);

const captureVisualState = (form: HTMLFormElement): void => {
    const computedStyle = getComputedStyle(form);
    form.style.opacity = computedStyle.opacity;
    form.style.transform = getTranslateY(computedStyle.transform);
};

const cancelAnimations = (animations: Animation[]): void => {
    animations.forEach((animation) => animation.cancel());
};

const clearVisualState = (form: HTMLFormElement): void => {
    form.style.opacity = '';
    form.style.transform = '';
};

const setFormAccessibility = (form: HTMLFormElement, active: boolean): void => {
    form.setAttribute('aria-hidden', String(!active));
    form.inert = !active;
};

const setActiveTab = (tabButtons: HTMLButtonElement[], tabName: AuthFormName): void => {
    tabButtons.forEach((button) => {
        const active = button.getAttribute('data-tab') === tabName;
        button.classList.toggle('active', active);
        button.setAttribute('aria-selected', String(active));
    });
};

const handleLogin = async (form: HTMLFormElement) => {
    const values = validateAuthFields(form, ['loginEmail', 'loginPassword']);
    if (!values) return;
    if (!validateEmail(values.loginEmail)) {
        NotificationManager.error('Please enter a valid email address');
        return;
    }

    const submitButton = form.querySelector<HTMLButtonElement>('button[type="submit"]');
    submitButton?.setAttribute('aria-busy', 'true');
    if (submitButton) submitButton.disabled = true;

    try {
        await LoaderManager.wrap(AuthService.login(values.loginEmail, values.loginPassword));

        const { has_preferences } = await LoaderManager.wrap(AuthService.checkPreferences());
        if (!has_preferences) {
            NotificationManager.queueForNextPage('Signed in. Complete your preferences to continue.', 'success');
            window.location.replace('/pages/onboarding/index.html');
        } else {
            NotificationManager.queueForNextPage('Welcome back.', 'success');
            window.location.replace('/pages/profile/index.html');
        }
    } catch (error) {
        handleError(error);
    } finally {
        submitButton?.removeAttribute('aria-busy');
        if (submitButton) submitButton.disabled = false;
    }
};

const handleRegister = async (form: HTMLFormElement) => {
    const values = validateAuthFields(form, ['registerName', 'registerEmail', 'registerPassword', 'confirmPassword']);
    if (!values) return;
    if (!validateEmail(values.registerEmail)) {
        NotificationManager.error('Please enter a valid email address');
        return;
    }

    if (values.registerPassword !== values.confirmPassword) {
        NotificationManager.error('Passwords do not match');
        return;
    }

    const submitButton = form.querySelector<HTMLButtonElement>('button[type="submit"]');
    submitButton?.setAttribute('aria-busy', 'true');
    if (submitButton) submitButton.disabled = true;

    try {
        await LoaderManager.wrap(
            AuthService.register({
                email: values.registerEmail,
                password: values.registerPassword,
                name: values.registerName,
            }),
        );

        NotificationManager.success('Registration successful! You can now login.');
        form.reset();
        document.querySelector<HTMLElement>('[data-tab="login"]')?.click();
    } catch (error) {
        handleError(error);
    } finally {
        submitButton?.removeAttribute('aria-busy');
        if (submitButton) submitButton.disabled = false;
    }
};

export function initializeAuth() {
    const forms = {
        login: document.getElementById('loginForm') as HTMLFormElement,
        register: document.getElementById('registerForm') as HTMLFormElement,
    };
    const formStage = document.querySelector<HTMLElement>('.auth-form-stage');
    const tabButtons = Array.from(document.querySelectorAll<HTMLButtonElement>('.tab-btn'));
    let activeForm: AuthFormName = 'login';
    let transitionVersion = 0;
    let transitionAnimations: Animation[] = [];
    let prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    const setInitialFormState = (): void => {
        clearVisualState(forms.login);
        clearVisualState(forms.register);
        forms.login.classList.remove('hidden');
        forms.register.classList.add('hidden');
        setFormAccessibility(forms.login, true);
        setFormAccessibility(forms.register, false);
    };

    const switchForm = (nextForm: AuthFormName): void => {
        if (!formStage || nextForm === activeForm) return;

        const outgoingForm = forms[activeForm];
        const incomingForm = forms[nextForm];
        activeForm = nextForm;
        const animationVersion = ++transitionVersion;
        const currentHeight = formStage.getBoundingClientRect().height;

        [forms.login, forms.register].forEach((form) => captureVisualState(form));
        cancelAnimations(transitionAnimations);
        transitionAnimations = [];

        formStage.style.height = `${currentHeight}px`;
        formStage.classList.add('is-transitioning');
        forms.login.classList.remove('hidden');
        forms.register.classList.remove('hidden');
        setActiveTab(tabButtons, nextForm);
        setFormAccessibility(outgoingForm, true);
        setFormAccessibility(incomingForm, false);

        const incomingHeight = getFormHeight(incomingForm);
        const outgoingOpacity = getComputedStyle(outgoingForm).opacity;
        const outgoingTransform = getTranslateY(getComputedStyle(outgoingForm).transform);

        outgoingForm.style.opacity = outgoingOpacity;
        outgoingForm.style.transform = outgoingTransform;
        incomingForm.style.opacity = '0';
        incomingForm.style.transform = 'translateY(8px)';

        const stageAnimation = formStage.animate(
            [{ height: `${currentHeight}px` }, { height: `${incomingHeight}px` }],
            {
                duration: prefersReducedMotion ? 0 : ENTER_DURATION,
                delay: prefersReducedMotion || incomingHeight > currentHeight ? 0 : ENTER_DELAY,
                easing: SWITCH_EASING,
                fill: 'forwards',
            },
        );
        const outgoingAnimation = outgoingForm.animate(
            [
                { opacity: Number(outgoingOpacity), transform: outgoingTransform },
                { opacity: 0, transform: 'translateY(8px)' },
            ],
            { duration: prefersReducedMotion ? 0 : EXIT_DURATION, easing: SWITCH_EASING, fill: 'forwards' },
        );
        const incomingAnimation = incomingForm.animate(
            [
                { opacity: 0, transform: 'translateY(8px)' },
                { opacity: 1, transform: 'translateY(0)' },
            ],
            {
                duration: prefersReducedMotion ? 0 : ENTER_DURATION,
                delay: prefersReducedMotion ? 0 : ENTER_DELAY,
                easing: SWITCH_EASING,
                fill: 'forwards',
            },
        );

        transitionAnimations = [stageAnimation, outgoingAnimation, incomingAnimation];

        Promise.all([stageAnimation.finished, outgoingAnimation.finished, incomingAnimation.finished])
            .then(() => {
                if (animationVersion !== transitionVersion) return;

                cancelAnimations(transitionAnimations);
                transitionAnimations = [];
                forms.login.classList.toggle('hidden', nextForm !== 'login');
                forms.register.classList.toggle('hidden', nextForm !== 'register');
                clearVisualState(forms.login);
                clearVisualState(forms.register);
                formStage.classList.remove('is-transitioning');
                formStage.style.height = '';
                setFormAccessibility(forms.login, nextForm === 'login');
                setFormAccessibility(forms.register, nextForm === 'register');
            })
            .catch(() => undefined);
    };

    Object.values(forms).forEach((form) => {
        form.setAttribute('novalidate', 'true');
        form.querySelectorAll('input').forEach((input) =>
            input.addEventListener('input', () => validateFormInput(input)),
        );
        form.addEventListener('submit', (e) => {
            e.preventDefault();
            if (form === forms.login) handleLogin(form);
            else handleRegister(form);
        });
    });

    tabButtons.forEach((button) => {
        button.addEventListener('click', () => {
            const tabName = button.getAttribute('data-tab');
            if (tabName === 'login' || tabName === 'register') switchForm(tabName);
        });
        button.addEventListener('keydown', (event) => {
            if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
            event.preventDefault();
            const currentIndex = tabButtons.indexOf(button);
            const direction = event.key === 'ArrowRight' ? 1 : -1;
            const nextButton = tabButtons[(currentIndex + direction + tabButtons.length) % tabButtons.length];
            nextButton.focus();
            nextButton.click();
        });
    });

    setInitialFormState();
    const reducedMotionQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
    reducedMotionQuery.addEventListener('change', (event) => {
        prefersReducedMotion = event.matches;
    });
}
