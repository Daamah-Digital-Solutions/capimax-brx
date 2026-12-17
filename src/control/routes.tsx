import { lazy, Suspense } from "react";
import { Navigate, Route } from "react-router-dom";
import { useControl } from "./ControlContext";
const ControlRoot = lazy(() => import("./ControlLayout"));
const DashboardPage = lazy(() => import("./pages/DashboardPage"));
const KpisPage = lazy(() => import("./pages/KpisPage"));
const SearchPage = lazy(() => import("./pages/SearchPage"));
const ScreenPage = lazy(() => import("./pages/ScreenPage"));
const DataPage = lazy(() => import("./pages/ScreenPage").then((m) => ({ default: m.DataPage })));
const PickPage = lazy(() => import("./pages/ScreenPage").then((m) => ({ default: m.PickPage })));
const RecordPage = lazy(() => import("./pages/RecordPage"));
const ApprovalsPage = lazy(() => import("./pages/ApprovalsPage"));
const RolesPage = lazy(() => import("./pages/RolesPage"));
const ExceptionsPage = lazy(() => import("./pages/ExceptionsPage"));
const ArchivePage = lazy(() => import("./pages/ArchivePage"));
const WalletComparePage = lazy(() => import("./pages/WalletComparePage"));
const ReportsLibraryPage = lazy(() => import("./pages/ReportsLibraryPage"));
const ReportRunPage = lazy(() => import("./pages/ReportRunPage"));
const ReportBuilderPage = lazy(() => import("./pages/ReportBuilderPage"));
const TemplatesPage = lazy(() => import("./pages/TemplatesPage"));
const SchedulesPage = lazy(() => import("./pages/SchedulesPage"));
const DownloadsPage = lazy(() => import("./pages/DownloadsPage"));
const QualityPage = lazy(() => import("./pages/QualityPage"));
const DictionaryPage = lazy(() => import("./pages/DictionaryPage"));
const AsOfPage = lazy(() => import("./pages/AsOfPage"));
const ApprovedDetailPage = lazy(() => import("./pages/ApprovedPage").then((m) => ({ default: m.ApprovedDetailPage })));
const ApprovedPage = lazy(() => import("./pages/ApprovedPage").then((m) => ({ default: m.ApprovedPage })));
const PackDetailPage = lazy(() => import("./pages/PacksPage").then((m) => ({ default: m.PackDetailPage })));
const PackNewPage = lazy(() => import("./pages/PacksPage").then((m) => ({ default: m.PackNewPage })));
const PacksPage = lazy(() => import("./pages/PacksPage").then((m) => ({ default: m.PacksPage })));
const AccountsPage = lazy(() => import("./pages/AccountsPage"));
const BankReconPage = lazy(() => import("./pages/BankReconPage"));
const ReconciliationPage = lazy(() => import("./pages/ReconciliationPage"));
const MoneyPage = lazy(() => import("./pages/MoneyPage"));
const FxPage = lazy(() => import("./pages/FxPage"));
const ProjectsPage = lazy(() => import("./pages/ProjectsPage"));
const RentPeriodsPage = lazy(() => import("./pages/RentPeriodsPage"));
const AlertsPage = lazy(() => import("./registers/pages").then((m) => ({ default: m.AlertsPage })));
const AssetsPage = lazy(() => import("./registers/pages").then((m) => ({ default: m.AssetsPage })));
const ExpensesPage = lazy(() => import("./registers/pages").then((m) => ({ default: m.ExpensesPage })));
const FeeImportPage = lazy(() => import("./registers/pages").then((m) => ({ default: m.FeeImportPage })));
const FeesPage = lazy(() => import("./registers/pages").then((m) => ({ default: m.FeesPage })));
const ProvidersPage = lazy(() => import("./registers/pages").then((m) => ({ default: m.ProvidersPage })));
const RecurringPage = lazy(() => import("./registers/pages").then((m) => ({ default: m.RecurringPage })));
const RegisterDocumentsPage = lazy(() => import("./registers/pages").then((m) => ({ default: m.RegisterDocumentsPage })));
const RightsPage = lazy(() => import("./registers/pages").then((m) => ({ default: m.RightsPage })));
const RegisterSettingsPage = lazy(() => import("./registers/settings"));

/** M15 / RL: the landing screen — the executive dashboard, or for a role without figures its unified search. */
function Home() {
  const { can } = useControl();
  return <Navigate to={can("numbers", "masked") ? "/control/dashboard/summary" : "/control/search"} replace />;
}

/** The Control Center (/control/…): its own shell, navigation and permissions. Every screen is loaded on
 *  demand, so the investor app never downloads the staff panel. */
export const controlRoutes = (
  <Route path="/control" element={<Suspense fallback={null}><ControlRoot /></Suspense>}>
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
