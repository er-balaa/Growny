import React, { useState, useEffect } from 'react';

const TOUR_STEPS = [
  {
    id: 'welcome',
    title: 'Welcome to Growny',
    description:
      'One calm workspace for your money, daily tasks, and personal notes. Write naturally — Growny organizes the details behind the scenes.',
    exampleLabel: 'Try saying',
    exampleText: '"Spent 450 on lunch and remind me to review invoices tomorrow"',
    view: 'chat',
  },
  {
    id: 'assistant',
    title: 'Ask or log from chat',
    description:
      'Log expenses, capture reminders, or ask for a breakdown of your spending and workload in plain language or by voice.',
    exampleLabel: 'For analysis',
    exampleText: '"How is my wealth and productivity looking this month?"',
    view: 'chat',
  },
  {
    id: 'wealth',
    title: 'Wealth Dashboard',
    description:
      'See your net balance, income, and expenses in one place. Select any slice of the chart to filter transactions by category.',
    exampleLabel: 'Updated automatically',
    exampleText: 'Every expense or income logged in chat appears here immediately.',
    view: 'money',
  },
  {
    id: 'productivity',
    title: 'Overview & Tasks',
    description:
      'Your tasks, reminders, and notes are prioritized automatically. Overdue items surface at the top so nothing slips.',
    exampleLabel: 'Sidebar views',
    exampleText: 'Switch between Overview, Tasks, Reminders, and Notes anytime.',
    view: 'all',
  },
  {
    id: 'documents',
    title: 'My Documents',
    description:
      'Keep reference files and personal documents alongside your finances and tasks. You can revisit this tour anytime from the sidebar.',
    exampleLabel: null,
    exampleText: null,
    view: 'knowledge',
  },
];

const OnboardingTour = ({ isOpen, onClose, onNavigateView }) => {
  const [stepIndex, setStepIndex] = useState(0);

  useEffect(() => {
    if (isOpen) setStepIndex(0);
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    const step = TOUR_STEPS[stepIndex];
    if (step?.view && onNavigateView) {
      onNavigateView(step.view);
    }
  }, [isOpen, stepIndex, onNavigateView]);

  useEffect(() => {
    if (!isOpen) return;
    const handleKey = (e) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const step = TOUR_STEPS[stepIndex];
  const isFirst = stepIndex === 0;
  const isLast = stepIndex === TOUR_STEPS.length - 1;

  const handleFinish = () => {
    if (onNavigateView) onNavigateView('chat');
    onClose();
  };

  return (
    <div className="tour-overlay" role="dialog" aria-modal="true" aria-labelledby="tour-title">
      <div className="tour-modal">
        <div className="tour-top">
          <span className="tour-counter">
            {String(stepIndex + 1).padStart(2, '0')} / {String(TOUR_STEPS.length).padStart(2, '0')}
          </span>
          <button className="tour-skip-btn" onClick={handleFinish} type="button">
            Skip
          </button>
        </div>

        <div className="tour-body">
          <h2 id="tour-title" className="tour-title">{step.title}</h2>
          <p className="tour-description">{step.description}</p>

          {step.exampleText && (
            <div className="tour-callout">
              <span className="tour-callout-label">{step.exampleLabel}</span>
              <p className="tour-callout-text">{step.exampleText}</p>
            </div>
          )}
        </div>

        <div className="tour-footer">
          <div className="tour-dots" aria-label="Tour progress">
            {TOUR_STEPS.map((s, idx) => (
              <button
                key={s.id}
                type="button"
                aria-label={`Step ${idx + 1}`}
                className={`tour-dot ${idx === stepIndex ? 'active' : ''}`}
                onClick={() => setStepIndex(idx)}
              />
            ))}
          </div>

          <div className="tour-actions">
            {!isFirst && (
              <button
                type="button"
                className="tour-btn-ghost"
                onClick={() => setStepIndex((prev) => prev - 1)}
              >
                Back
              </button>
            )}
            <button
              type="button"
              className="tour-btn-primary"
              onClick={isLast ? handleFinish : () => setStepIndex((prev) => prev + 1)}
            >
              {isLast ? 'Get started' : 'Continue'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};

export default OnboardingTour;
