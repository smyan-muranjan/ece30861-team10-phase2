import { ReactNode } from 'react'
import './Card.css'

interface CardProps {
  children: ReactNode
  title?: string
  className?: string
  headerActions?: ReactNode
}

export default function Card({ children, title, className = '', headerActions }: CardProps) {
  return (
    <div className={`card ${className}`}>
      {title && (
        <div className="card-header">
          <h2 className="card-title">{title}</h2>
          {headerActions && <div className="card-actions">{headerActions}</div>}
        </div>
      )}
      <div className="card-body">{children}</div>
    </div>
  )
}


