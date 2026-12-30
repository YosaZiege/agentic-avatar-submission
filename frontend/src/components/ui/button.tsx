import * as React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '../../lib/utils'

const buttonVariants = cva(
  'inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#d97736] disabled:pointer-events-none disabled:opacity-45 cursor-pointer select-none',
  {
    variants: {
      variant: {
        default: 'bg-[#d97736] text-[#111110] font-semibold hover:bg-[#e58444]',
        secondary:
          'bg-[#1e1e1b] text-[#ecebe4] border border-[#2f2f2a] hover:bg-[#262622] hover:border-[#3d3d37]',
        outline:
          'border border-[#2a2a26] bg-transparent text-[#d5d4cc] hover:bg-[#1e1e1b] hover:text-[#ecebe4]',
        ghost: 'text-[#9b9a92] hover:bg-[#1e1e1b] hover:text-[#ecebe4]',
        destructive: 'bg-[#b93b37] text-white hover:bg-[#cc4742]',
        success: 'bg-[#2f7d54] text-[#f5f5f0] font-medium hover:bg-[#389363]',
      },
      size: {
        default: 'h-8 px-3',
        sm: 'h-7 px-2.5 text-xs',
        xs: 'h-6 px-2 text-[11px]',
        icon: 'h-7 w-7',
      },
    },
    defaultVariants: {
      variant: 'default',
      size: 'default',
    },
  },
)

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, ...props }, ref) => (
    <button ref={ref} className={cn(buttonVariants({ variant, size, className }))} {...props} />
  ),
)
Button.displayName = 'Button'
