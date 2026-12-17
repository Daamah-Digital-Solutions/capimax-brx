import { Navigate, Route } from "react-router-dom";
import ControlRoot from "./ControlLayout";
import DashboardPage from "./pages/DashboardPage";
import KpisPage from "./pages/KpisPage";
import SearchPage from "./pages/SearchPage";
import ScreenPage, { DataPage, PickPage } from "./pages/ScreenPage";
import RecordPage from "./pages/RecordPage";
import ApprovalsPage from "./pages/ApprovalsPage";
import RolesPage from "./pages/RolesPage";
import ExceptionsPage from "./pages/ExceptionsPage";
import ArchivePage from "./pages/ArchivePage";
import WalletComparePage from "./pages/WalletComparePage";
import ReportsLibraryPage from "./pages/ReportsLibraryPage";
import ReportRunPage from "./pages/ReportRunPage";
import ReportBuilderPage from "./pages/ReportBuilderPage";
import TemplatesPage from "./pages/TemplatesPage";
import SchedulesPage from "./pages/SchedulesPage";
import DownloadsPage from "./pages/DownloadsPage";
import QualityPage from "./pages/QualityPage";
import DictionaryPage from "./pages/DictionaryPage";
import AsOfPage from "./pages/AsOfPage";
import { ApprovedDetailPage, ApprovedPage } from "./pages/ApprovedPage";
import { PackDetailPage, PackNewPage, PacksPage } from "./pages/PacksPage";
import AccountsPage from "./pages/AccountsPage";
import BankReconPage from "./pages/BankReconPage";
import ReconciliationPage from "./pages/ReconciliationPage";
import MoneyPage from "./pages/MoneyPage";
import FxPage from "./pages/FxPage";
import ProjectsPage from "./pages/ProjectsPage";
import RentPeriodsPage from "./pages/RentPeriodsPage";
import { useControl } from "./ControlContext";
import { AlertsPage, AssetsPage, ExpensesPage, FeeImportPage, FeesPage, ProvidersPage, RecurringPage, RegisterDocumentsPage, RightsPage } from "./registers/pages";
import RegisterSettingsPage from "./registers/settings";

/** M15 / RL: the landing screen — the executive dashboard, or for a role without figures its unified search. */
function Home() {
  const { can } = useControl();
  return <Navigate to={can("numbers", "masked") ? "/control/dashboard/summary" : "/control/search"} replace />;
}

/** The Control Center (/control/…): its own shell, navigation and permissions. */
export const controlRoutes = (
  <Route path="/control" element={<ControlRoot />}>
    <Route index element={<Home />} />
    {/* M01 */}
    <Route path="dashboard/:screen" element={<DashboardPage />} />
    <Route path="kpis" element={<KpisPage />} />
    {/* M02 + generic screens, lists and profiles */}
    <Route path="search" element={<SearchPage />} />
    <Route path="s/:code" element={<ScreenPage />} />
    <Route path="data/:dataset" element={<DataPage />} />
    <Route path="pick/:entity" element={<PickPage />} />
    <Route path="record/:entity/:id" element={<RecordPage />} />
    {/* M03 */}
    <Route path="archive" element={<ArchivePage />} />
    {/* M04 / M05 setup */}
    <Route path="projects" element={<ProjectsPage />} />
    <Route path="rent-periods" element={<RentPeriodsPage />} />
    {/* M07 / M08 */}
    <Route path="markets/secondary" element={<DashboardPage key="secondary" screen="secondary" />} />
    <Route path="markets/secondary/analytics" element={<DashboardPage key="secondary_analytics" screen="secondary_analytics" />} />
    <Route path="markets/liquidity" element={<DashboardPage key="lp_market" screen="lp_market" />} />
    {/* M09 */}
    <Route path="finance/accounts" element={<AccountsPage />} />
    <Route path="finance/bank" element={<BankReconPage />} />
    <Route path="finance/reconciliation" element={<ReconciliationPage />} />
    <Route path="finance/money" element={<MoneyPage />} />
    <Route path="finance/fx" element={<FxPage />} />
    {/* M10 */}
    <Route path="wallets/compare" element={<WalletComparePage />} />
    {/* M12 */}
    <Route path="exceptions" element={<ExceptionsPage />} />
    {/* M17–M20: the registers (provider fees, technical assets, expenses, ownership & rights) */}
    <Route path="registers/fees" element={<FeesPage />} />
    <Route path="registers/fees/import" element={<FeeImportPage />} />
    <Route path="registers/providers" element={<ProvidersPage />} />
    <Route path="registers/assets" element={<AssetsPage />} />
    <Route path="registers/alerts" element={<AlertsPage />} />
    <Route path="registers/expenses" element={<ExpensesPage key="all" />} />
    <Route path="registers/expenses/approvals" element={<ExpensesPage key="approvals" view="approvals" />} />
    <Route path="registers/recurring" element={<RecurringPage />} />
    <Route path="registers/rights" element={<RightsPage />} />
    <Route path="registers/documents" element={<RegisterDocumentsPage />} />
    <Route path="registers/settings" element={<RegisterSettingsPage />} />
    {/* M13 */}
    <Route path="reports" element={<ReportsLibraryPage />} />
    <Route path="reports/run/:code" element={<ReportRunPage />} />
    <Route path="reports/builder" element={<ReportBuilderPage />} />
    <Route path="reports/templates" element={<TemplatesPage />} />
    <Route path="reports/schedules" element={<SchedulesPage />} />
    <Route path="downloads" element={<DownloadsPage />} />
    {/* M14 */}
    <Route path="quality" element={<QualityPage />} />
    <Route path="dictionary" element={<DictionaryPage />} />
    <Route path="history/as-of" element={<AsOfPage />} />
    <Route path="history/approved" element={<ApprovedPage />} />
    <Route path="history/approved/:id" element={<ApprovedDetailPage />} />
    {/* M15 */}
    <Route path="staff" element={<RolesPage key="staff" view="staff" />} />
    <Route path="roles" element={<RolesPage key="roles" view="roles" />} />
    <Route path="approvals" element={<ApprovalsPage />} />
    {/* M16 */}
    <Route path="packs" element={<PacksPage />} />
    <Route path="packs/new" element={<PackNewPage />} />
    <Route path="packs/:id" element={<PackDetailPage />} />
    <Route path="*" element={<Home />} />
  </Route>
);
