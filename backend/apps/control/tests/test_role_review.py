"""ROLE — the 8 ready roles of proposal §08, cell by cell as the proposal writes them."""
from django.test import TestCase

from apps.control.models import CAPABILITIES, StaffRole
from apps.control.permissions import effective_level, grant_for

from .helpers import staff

# The proposal's table, in its column order: numbers & reports · personal data · ID documents · full bank
# data · edit · approve · export ("—" = no access).
PROPOSAL = {
    "general_manager": "full · full · full · full · full · full · full",
    "executive": "full · view · — · masked · — · full · full",
    "finance": "full · view · — · full · full · full · full",
    "compliance": "full · full · full · view · full · full · full",
    "operations": "full · view · — · masked · full · — · view",
    "customer_service": "— · view · — · masked · full · — · —",
    "auditor": "full · view · view · view · — · — · view",
    "external_dd": "masked · masked · — · — · — · — · masked",
}
WORD = {"full": "full", "view": "view", "masked": "masked", "—": "none"}


class ProposalRoleTableTests(TestCase):
    def test_every_ready_role_is_the_proposal_row(self):
        self.assertEqual(list(CAPABILITIES), ["numbers", "personal", "id_documents", "bank", "edit", "approve",
                                              "export"])
        for code, row in PROPOSAL.items():
            want = [WORD[x.strip()] for x in row.split("·")]
            role = StaffRole.objects.get(code=code)
            got = [effective_level(c, role.permissions[c]) for c in CAPABILITIES]
            # export "view" (operations, auditor): a file of what the role sees — the full file, each column at
            # the role's own level for its data type (M15-C1: a file is full, masked or refused)
            want = [("full" if c == "export" and w == "view" else w) for c, w in zip(CAPABILITIES, want)]
            self.assertEqual(got, want, code)
            g = grant_for(staff(f"{code}@rl.ex", code))
            self.assertEqual([g.level(c) for c in CAPABILITIES], got, code)
