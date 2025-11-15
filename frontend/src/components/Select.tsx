import { SelectHTMLAttributes, LabelHTMLAttributes, ReactNode } from 'react'
import './Select.css'

interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label: string
  error?: string
  helperText?: string
  labelProps?: LabelHTMLAttributes<HTMLLabelElement>
  children: ReactNode
}

export default function Select({
  label,
  error,
  helperText,
  id,
  labelProps,
  className = '',
  required,
  children,
  ...props
}: SelectProps) {
  const selectId = id || `select-${label.toLowerCase().replace(/\s+/g, '-')}`
  const errorId = error ? `${selectId}-error` : undefined
  const helperId = helperText ? `${selectId}-helper` : undefined
  const ariaDescribedBy = [errorId, helperId].filter(Boolean).join(' ') || undefined

  return (
    <div className="select-group">
      <label
        htmlFor={selectId}
        className="select-label"
        {...labelProps}
      >
        {label}
        {required && <span className="required-indicator" aria-label="required">*</span>}
      </label>
      <select
        id={selectId}
        className={`select ${error ? 'select-error' : ''} ${className}`}
        aria-invalid={error ? 'true' : undefined}
        aria-describedby={ariaDescribedBy}
        aria-required={required}
        required={required}
        {...props}
      >
        {children}
      </select>
      {error && (
        <div id={errorId} className="select-error-message" role="alert">
          {error}
        </div>
      )}
      {helperText && !error && (
        <div id={helperId} className="select-helper-text">
          {helperText}
        </div>
      )}
    </div>
  )
}


