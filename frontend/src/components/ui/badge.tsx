import * as React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '../../lib/utils'

const badgeVariants = cva(
  'inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium leading-none',
  {
    variants: {
      variant: {
        default: 'bg-[#2b231d] text-[#eb9a63] border border-[#4a3424]',
        secondary: 'bg-[#1f1f1c] text-[#a5a49c] border border-[#2e2e29]',
        success: 'bg-[#17281f] text-[#6cc694] border border-[#244332]',
        warning: 'bg-[#2a2417] text-[#e1b860] border border-[#463a21]',
        destructive: 'bg-[#2b1919] text-[#eb7b77] border border-[#492726]',
      },
    },
    defaultVariants: {
      variant: 'secondary',
    },
  },
)

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />
}
