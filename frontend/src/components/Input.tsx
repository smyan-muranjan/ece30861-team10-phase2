import { InputHTMLAttributes, LabelHTMLAttributes } from 'react'
import './Input.css'

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string
  error?: string
  helperText?: string
  labelProps?: LabelHTMLAttributes<HTMLLabelElement>
}

export default function Input({
  label,
  error,
  helperText,
  id,
  labelProps,
  className = '',
  required,
  ...props
}: InputProps) {
  const inputId = id || `input-${label.toLowerCase().replace(/\s+/g, '-')}`
  const errorId = error ? `${inputId}-error` : undefined
  const helperId = helperText ? `${inputId}-helper` : undefined
  const ariaDescribedBy = [errorId, helperId].filter(Boolean).join(' ') || undefined

  return (
    <div className="input-group">
      <label
        htmlFor={inputId}
        className="input-label"
        {...labelProps}
      >
        {label}
        {required && <span className="required-indicator" aria-label="required">*</span>}
      </label>
      <input
        id={inputId}
        className={`input ${error ? 'input-error' : ''} ${className}`}
        aria-invalid={error ? 'true' : undefined}
        aria-describedby={ariaDescribedBy}
        aria-required={required}
        required={required}
        {...props}
      />
      {error && (
        <div id={errorId} className="input-error-message" role="alert">
          {error}
        </div>
      )}
      {helperText && !error && (
        <div id={helperId} className="input-helper-text">
          {helperText}
        </div>
      )}
    </div>
  )
}


