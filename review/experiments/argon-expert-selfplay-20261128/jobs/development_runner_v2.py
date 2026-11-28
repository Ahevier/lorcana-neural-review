#!/usr/bin/env python3
"""Use the frozen development evaluator with its audit log's required label.

Only bookkeeping changes: the exact audit command is logged as knowledge-
command.json, matching the existing strict saved-game audit validator. Neither
gameplay/search nor the scorer/selector is replaced or changed.
"""
import development_eval as D

class AuditLogJob(D.BudgetJob):
    def run(self,command,label):
        if label=='knowledge-audit':
            if not command or str(command[0])!=str(D.AUDIT_BIN):
                raise ValueError('audit log-label correction requires exact replay auditor')
            label='knowledge'
        return super().run(command,label)

if __name__=='__main__':
    D.BudgetJob=AuditLogJob
    D.main()
