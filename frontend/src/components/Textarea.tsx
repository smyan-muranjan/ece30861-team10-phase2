import { TextareaHTMLAttributes, LabelHTMLAttributes } from 'react'
import './Textarea.css'

interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label: string
  error?: string
  helperText?: string
  labelProps?: LabelHTMLAttributes<HTMLLabelElement>
}

export default function Textarea({
  label,
  error,
  helperText,
  id,
  labelProps,
  className = '',
  required,
  ...props
}: TextareaProps) {
  const textareaId = id || `textarea-${label.toLowerCase().replace(/\s+/g, '-')}`
  const errorId = error ? `${textareaId}-error` : undefined
  const helperId = helperText ? `${textareaId}-helper` : undefined
  const ariaDescribedBy = [errorId, helperId].filter(Boolean).join(' ') || undefined

  return (
    <div className="textarea-group">
      <label
        htmlFor={textareaId}
        className="textarea-label"
        {...labelProps}
      >
        {label}
        {required && <span className="required-indicator" aria-label="required">*</span>}
      </label>
      <textarea
        id={textareaId}
        className={`textarea ${error ? 'textarea-error' : ''} ${className}`}
        aria-invalid={error ? 'true' : undefined}
        aria-describedby={ariaDescribedBy}
        aria-required={required}
        required={required}
        {...props}
      />
      {error && (
        <div id={errorId} className="textarea-error-message" role="alert">
          {error}
        </div>
      )}
      {helperText && !error && (
        <div id={helperId} className="textarea-helper-text">
          {helperText}
        </div>
      )}
    </div>
  )
}


