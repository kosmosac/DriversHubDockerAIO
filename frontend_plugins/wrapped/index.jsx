import { useCallback, useContext, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import {
  Alert, Avatar, Box, Button, ButtonGroup, Card, CardContent, Chip, CircularProgress, FormControlLabel,
  MenuItem, Select, Stack, Switch, Typography, useTheme,
} from "@mui/material";
import {
  AutoAwesomeRounded, BedtimeOffRounded, BusinessRounded, CalendarMonthRounded, DirectionsCarRounded, DonutLargeRounded, FlagRounded,
  Inventory2Rounded, LocalGasStationRounded, LocalShippingRounded, PersonOffRounded, PersonRounded, PublicRounded,
  RouteRounded, SatelliteAltRounded, ScaleRounded, ShareRounded, TaskAltRounded, TimerRounded, TripOriginRounded,
} from "@mui/icons-material";
import { AppContext } from "../../context";
import { getAuthToken } from "../../functions";
import i18n from "../../i18n";

const COPY = {
  de: { title: "Jahresrückblick", driverTitle: "Dein Fahrerjahr {{year}}", sharedTitle: "Fahrerjahr {{year}} von {{name}}", companyTitle: "Unser VTC-Jahr {{year}}", mine: "Mein Fahrerjahr", company: "VTC-Jahr", jobs: "Aufträge", distance: "Gefahrene Kilometer", time: "Fahrzeit", days: "Aktive Tage", mass: "Bewegtes Gewicht", fuel: "Verbrauchter Kraftstoff", cargo: "Häufigste Frachten", starts: "Häufigste Abfahrtsorte", destinations: "Häufigste Destinationen", vehicles: "Häufigste Fahrzeuge", jobBreakdown: "Auftragsmix", byGame: "Nach Spiel", byType: "Nach Auftragsart", longest: "Längster Auftrag", drivenBy: "Gefahren von", driverUnavailable: "Ehemaliger Fahrer", months: "Monat für Monat", perspective: "Das Jahr in anderen Maßstäben", earth: "mal um die Erde", roadDays: "volle Tage am Steuer", issWeight: "mal das Gewicht der ISS bewegt", weekly: "Aufträge pro Woche", public: "Öffentlich", share: "Teilen", copied: "Link kopiert", empty: "Für dieses Jahr wurde noch kein Rückblick erzeugt.", topDrivers: "Aktivste Fahrer", delivered: "abgeschlossen", cancelled: "abgebrochen", preliminary: "Dieser Jahresrückblick ist noch nicht final und berücksichtigt Daten bis {{date}}.", truckJobs: "LKW-Aufträge", carJobs: "PKW-Aufträge", coachJobs: "Reisebus-Aufträge" },
  en: { title: "Wrapped", driverTitle: "Your driving year {{year}}", sharedTitle: "{{name}}'s driving year {{year}}", companyTitle: "Our VTC year {{year}}", mine: "My driving year", company: "VTC year", jobs: "Jobs", distance: "Kilometres driven", time: "Driving time", days: "Active days", mass: "Weight moved", fuel: "Fuel consumed", cargo: "Top cargo", starts: "Top departure cities", destinations: "Top destination cities", vehicles: "Top vehicles", jobBreakdown: "Job mix", byGame: "By game", byType: "By job type", longest: "Longest job", drivenBy: "Driven by", driverUnavailable: "Retired Driver", months: "Month by month", perspective: "The year in different measures", earth: "times around Earth", roadDays: "full days behind the wheel", issWeight: "times the weight of the ISS moved", weekly: "jobs per week", public: "Public", share: "Share", copied: "Link copied", empty: "No year in review has been generated for this year.", topDrivers: "Top drivers", delivered: "delivered", cancelled: "cancelled", preliminary: "This year in review is not final yet and includes data through {{date}}.", truckJobs: "Truck jobs", carJobs: "Car jobs", coachJobs: "Coach jobs" },
};

const text = () => COPY[i18n.language?.split("-")[0]] || COPY.en;
const interpolate = (value, variables) => Object.entries(variables).reduce((result, [key, replacement]) => result.replace(`{{${key}}}`, replacement), value);
const number = value => new Intl.NumberFormat(i18n.language || "en").format(Math.round(Number(value) || 0));
const decimal = value => new Intl.NumberFormat(i18n.language || "en", { maximumFractionDigits: 2 }).format(Number(value) || 0);
const hours = seconds => `${number((seconds || 0) / 3600)} h`;
const normalizedColor = (value, fallback) => {
  const color = String(value || "").trim();
  return /^#[0-9a-f]{6}$/i.test(color) ? color : /^[0-9a-f]{6}$/i.test(color) ? `#${color}` : fallback;
};

async function api(path, options = {}, authenticated = true) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  const token = getAuthToken();
  if (authenticated && token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(path, { ...options, headers });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

function Metric({ detail, icon, label, value }) {
  return <Card><CardContent><Stack direction="row" spacing={1} alignItems="center"><Box sx={{ color: "text.secondary", display: "flex" }}>{icon}</Box><Typography color="text.secondary">{label}</Typography></Stack><Stack direction="row" justifyContent="space-between" alignItems="baseline" spacing={1}><Typography variant="h5">{value}</Typography>{detail && <Typography variant="caption" color="text.secondary" noWrap>{detail}</Typography>}</Stack></CardContent></Card>;
}

function TopList({ icon, title, items, suffix }) {
  return <Card variant="outlined" sx={{ height: "100%" }}><CardContent><Stack direction="row" spacing={1} alignItems="center" mb={1}><Box sx={{ color: "text.secondary", display: "flex" }}>{icon}</Box><Typography variant="h6">{title}</Typography></Stack>
    <Stack spacing={1}>{(items || []).map((item, index) => <Box key={`${item.name}-${index}`} sx={{ display: "flex", justifyContent: "space-between", gap: 2 }}><Typography>{index + 1}. {item.name}</Typography><Typography color="text.secondary">{number(item.count)}{suffix || ""}</Typography></Box>)}</Stack>
  </CardContent></Card>;
}

function JobBreakdown({ games, types, total, accentColor }) {
  const tr = text();
  const gameNames = { ETS2: "Euro Truck Simulator 2", ATS: "American Truck Simulator" };
  const typeNames = { truck: tr.truckJobs, car: tr.carJobs, coach: tr.coachJobs };
  const Group = ({ title, items, names }) => <Box><Typography variant="subtitle1" fontWeight="bold" gutterBottom>{title}</Typography><Stack spacing={1.5}>{(items || []).map(item => {
    const percentage = total > 0 ? item.count / total * 100 : 0;
    return <Box key={item.name}><Stack direction="row" justifyContent="space-between" spacing={2}><Typography>{names[item.name] || item.name}</Typography><Typography color="text.secondary">{number(item.count)} · {percentage.toFixed(1)}%</Typography></Stack><Box sx={{ height: 6, mt: 0.5, borderRadius: 3, bgcolor: "action.hover" }}><Box sx={{ width: `${percentage}%`, height: "100%", borderRadius: 3, bgcolor: accentColor }} /></Box></Box>;
  })}</Stack></Box>;
  return <Card><CardContent><Stack direction="row" spacing={1} alignItems="center" mb={1}><Box sx={{ color: "text.secondary", display: "flex" }}><DonutLargeRounded /></Box><Typography variant="h6">{tr.jobBreakdown}</Typography></Stack><Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", md: "1fr 1fr" }, gap: 3 }}><Group title={tr.byGame} items={games} names={gameNames} /><Group title={tr.byType} items={types} names={typeNames} /></Box></CardContent></Card>;
}

function WrappedView({ data }) {
  const tr = text();
  const { webConfig } = useContext(AppContext);
  const theme = useTheme();
  const accentColor = normalizedColor(webConfig?.color, theme.palette.info.main);
  const totals = data.totals;
  const comparisons = [
    [<PublicRounded />, tr.earth, totals.distance / 40075, ""],
    [<BedtimeOffRounded />, tr.roadDays, totals.driving_time / 86400, ""],
    [<SatelliteAltRounded />, tr.issWeight, totals.cargo_mass / 420000, ""],
    [null, tr.weekly, totals.jobs / 52, "Ø "],
  ];
  const monthMax = Math.max(1, ...data.monthly.map(month => month.distance));
  return <Stack spacing={2}>
    <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr 1fr", md: "repeat(3, 1fr)", xl: "repeat(6, 1fr)" }, gap: 2 }}>
      <Metric icon={<LocalShippingRounded fontSize="small" />} label={tr.distance} value={`${number(totals.distance)} km`} />
      <Metric icon={<TaskAltRounded fontSize="small" />} label={tr.jobs} value={number(totals.jobs)} detail={`${number(totals.delivered)} ${tr.delivered} · ${number(totals.cancelled)} ${tr.cancelled}`} />
      <Metric icon={<TimerRounded fontSize="small" />} label={tr.time} value={hours(totals.driving_time)} />
      <Metric icon={<CalendarMonthRounded fontSize="small" />} label={tr.days} value={number(totals.active_days)} />
      <Metric icon={<ScaleRounded fontSize="small" />} label={tr.mass} value={`${number(totals.cargo_mass / 1000)} t`} />
      <Metric icon={<LocalGasStationRounded fontSize="small" />} label={tr.fuel} value={`${number(totals.fuel)} l`} />
    </Box>
    <Card sx={{ bgcolor: "primary.main", color: "primary.contrastText" }}><CardContent><Typography variant="h6">{tr.perspective}</Typography><Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr 1fr", md: "repeat(4, 1fr)" }, gap: 2, mt: 2 }}>{comparisons.map(([icon, label, value, prefix]) => <Box key={label}><Stack direction="row" spacing={1} alignItems="center">{icon && <Box sx={{ display: "flex" }}>{icon}</Box>}<Typography variant="h4">{prefix}{decimal(value)}</Typography></Stack><Typography>{label}</Typography></Box>)}</Box></CardContent></Card>
    {data.scope === "company" && data.top_drivers?.length > 0 && <Card variant="outlined"><CardContent><Typography variant="h6" gutterBottom>{tr.topDrivers}</Typography><Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", sm: "repeat(2, minmax(0, 1fr))", lg: "repeat(3, minmax(0, 1fr))", xl: "repeat(5, minmax(0, 1fr))" }, gap: 1.5 }}>{data.top_drivers.map(driver => <Stack key={driver.userid} direction="row" spacing={1.5} alignItems="center" sx={{ minWidth: 0, p: 1.5, borderRadius: 1, bgcolor: "action.hover" }}><Avatar src={!driver.unavailable && driver.avatar ? driver.avatar : undefined}>{driver.unavailable ? <PersonOffRounded fontSize="small" /> : null}</Avatar><Box sx={{ minWidth: 0 }}><Typography noWrap title={driver.unavailable ? tr.driverUnavailable : driver.name}>{driver.unavailable ? tr.driverUnavailable : driver.name}</Typography><Typography variant="body2" color="text.secondary" noWrap>{number(driver.distance)} km · {number(driver.jobs)} {tr.jobs}</Typography></Box></Stack>)}</Box></CardContent></Card>}
    <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", md: "1fr 1fr" }, gap: 2 }}>
      <TopList icon={<Inventory2Rounded />} title={tr.cargo} items={data.cargo} />
      <TopList icon={<DirectionsCarRounded />} title={tr.vehicles} items={data.vehicles} />
      <TopList icon={<TripOriginRounded />} title={tr.starts} items={data.source_cities} />
      <TopList icon={<FlagRounded />} title={tr.destinations} items={data.destination_cities} />
    </Box>
    <JobBreakdown games={data.games} types={data.job_types} total={totals.jobs} accentColor={accentColor} />
    {data.longest_job && <Card variant="outlined"><CardContent><Stack direction="row" spacing={1} alignItems="center" mb={1}><Box sx={{ color: "text.secondary", display: "flex" }}><RouteRounded /></Box><Typography variant="h6">{tr.longest}</Typography></Stack><Stack direction={{ xs: "column", sm: "row" }} spacing={2} alignItems={{ xs: "flex-start", sm: "center" }} justifyContent="space-between"><Box sx={{ minWidth: 0 }}><Typography variant="h5">{data.longest_job.source_city} → {data.longest_job.destination_city}</Typography><Typography>{data.longest_job.cargo} · {number(data.longest_job.distance)} km</Typography></Box>{data.scope === "company" && data.longest_job.driver && <Stack direction="row" spacing={1.5} alignItems="center" sx={{ flexShrink: 0, minWidth: { sm: 220 }, p: 1.5, borderRadius: 1, bgcolor: "action.hover" }}><Avatar src={!data.longest_job.driver.unavailable && data.longest_job.driver.avatar ? data.longest_job.driver.avatar : undefined}>{data.longest_job.driver.unavailable ? <PersonOffRounded fontSize="small" /> : null}</Avatar><Box><Typography variant="caption" color="text.secondary">{tr.drivenBy}</Typography><Typography>{data.longest_job.driver.unavailable ? tr.driverUnavailable : data.longest_job.driver.name}</Typography></Box></Stack>}</Stack></CardContent></Card>}
    <Card variant="outlined"><CardContent><Stack direction="row" spacing={1} alignItems="center" mb={1}><Box sx={{ color: "text.secondary", display: "flex" }}><CalendarMonthRounded /></Box><Typography variant="h6">{tr.months}</Typography></Stack><Stack spacing={1}>{data.monthly.map((month, index) => <Stack key={index} direction="row" spacing={{ xs: 1, sm: 2 }} alignItems="center"><Typography sx={{ width: 35, flexShrink: 0 }}>{new Intl.DateTimeFormat(i18n.language || "en", { month: "short" }).format(new Date(Date.UTC(2020, index, 1)))}</Typography><Box sx={{ flex: 1, minWidth: 30, height: 10, borderRadius: 5, bgcolor: "action.hover" }}><Box sx={{ width: `${month.distance / monthMax * 100}%`, height: "100%", borderRadius: 5, bgcolor: accentColor }} /></Box><Stack direction={{ xs: "column", sm: "row" }} spacing={{ sm: 2 }} sx={{ minWidth: { xs: 85, sm: 190 }, textAlign: "right" }}><Typography sx={{ minWidth: { sm: 105 } }}>{number(month.distance)} km</Typography><Typography color="text.secondary" sx={{ minWidth: { sm: 65 } }}>{hours(month.driving_time)}</Typography></Stack></Stack>)}</Stack></CardContent></Card>
    {!data.final && <Typography variant="caption" color="text.secondary" textAlign="right">{tr.preliminary.replace("{{date}}", new Intl.DateTimeFormat(i18n.language || "en", { dateStyle: "medium", timeStyle: "short" }).format(new Date(data.generated_at * 1000)))}</Typography>}
  </Stack>;
}

function WrappedPage({ publicView = false }) {
  const { token } = useParams();
  const { apiPath, curUID, curUser, vtcBanner, webConfig } = useContext(AppContext);
  const theme = useTheme();
  const accentColor = normalizedColor(webConfig?.color, theme.palette.info.main);
  const scopeButton = active => active ? {
    bgcolor: accentColor,
    color: theme.palette.getContrastText(accentColor),
    "&:hover": { bgcolor: accentColor, filter: "brightness(0.9)" },
  } : {};
  const accentControl = {
    bgcolor: accentColor,
    color: theme.palette.getContrastText(accentColor),
    "&:hover": { bgcolor: accentColor, filter: "brightness(0.9)" },
  };
  const publicSwitch = {
    "& .MuiSwitch-track": { bgcolor: theme.palette.text.secondary, opacity: 0.45 },
    "& .MuiSwitch-switchBase.Mui-checked": { color: accentColor },
    "& .MuiSwitch-switchBase.Mui-checked + .MuiSwitch-track": { bgcolor: accentColor, opacity: 0.65 },
  };
  const memberStatusKnown = curUID === null || curUser?.userid !== undefined;
  const hasMemberProfile = curUID !== null && curUser?.userid !== undefined && curUser.userid !== null && curUser.userid !== -1;
  const [scope, setScope] = useState(publicView || (curUID !== null && (!memberStatusKnown || hasMemberProfile)) ? "driver" : "company");
  const [years, setYears] = useState([]);
  const [year, setYear] = useState("");
  const [data, setData] = useState(null);
  const [share, setShare] = useState({ public: false, token: null });
  const [shareStatus, setShareStatus] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);
  const tr = text();

  useEffect(() => {
    if (!publicView && memberStatusKnown && !hasMemberProfile && scope !== "company") setScope("company");
  }, [hasMemberProfile, memberStatusKnown, publicView, scope]);

  const base = publicView ? `${apiPath}/wrapped/shared/${token}` : scope === "company" ? `${apiPath}/wrapped/company` : `${apiPath}/wrapped`;
  const loadYears = useCallback(async () => {
    setBusy(true); setError(""); setData(null);
    try {
      const result = await api(`${base}/years`, {}, !publicView && curUID !== null);
      setYears(result.years || []); setYear(result.years?.[0] || "");
      if (!publicView && scope === "driver") setShare(await api(`${apiPath}/wrapped/share`));
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }, [apiPath, base, curUID, publicView, scope]);

  useEffect(() => { loadYears(); }, [loadYears]);
  useEffect(() => {
    if (!year) return;
    setBusy(true); setError("");
    api(publicView ? `${base}/${year}` : scope === "company" ? `${base}/${year}` : `${apiPath}/wrapped/driver/${year}`, {}, !publicView && curUID !== null)
      .then(setData).catch(err => setError(err.message)).finally(() => setBusy(false));
  }, [apiPath, base, curUID, publicView, scope, year]);

  const setPublic = async enabled => {
    setError(""); setShareStatus("");
    try { setShare(await api(`${apiPath}/wrapped/share`, { method: "PATCH", body: JSON.stringify({ public: enabled }) })); }
    catch (err) { setError(err.message); }
  };
  const shareUrl = share.token ? `${window.location.origin}/ext/wrapped/shared/${share.token}` : "";
  const driverBanner = data?.scope === "driver" && data.profile?.userid !== undefined && webConfig?.plugins?.includes("banner")
    ? `${apiPath}/member/banner?userid=${encodeURIComponent(data.profile.userid)}`
    : "";
  const headerBanner = data?.scope === "company" ? vtcBanner : driverBanner;
  const shareWrapped = async () => {
    if (navigator.share) {
      try { await navigator.share({ title: `Drivers Hub Wrapped – ${data?.profile?.name || ""}`, url: shareUrl }); return; }
      catch (err) { if (err.name === "AbortError") return; }
    }
    try { await navigator.clipboard.writeText(shareUrl); setShareStatus(tr.copied); window.setTimeout(() => setShareStatus(""), 2500); }
    catch { setError("Unable to share this link."); }
  };
  const pageTitle = !data ? tr.title
    : data.scope === "company" ? interpolate(tr.companyTitle, { year: data.year })
    : publicView ? interpolate(tr.sharedTitle, { year: data.year, name: data.profile?.name || "" })
    : interpolate(tr.driverTitle, { year: data.year });

  return <Box sx={{ width: "100%", pb: 4 }}>
    <Card sx={{ mb: 2, overflow: "hidden" }}>
      {headerBanner && <Box key={headerBanner} component="img" src={headerBanner} alt="" onError={event => { event.currentTarget.style.display = "none"; }} sx={{ display: "block", width: "100%", aspectRatio: "17 / 3", objectFit: "cover" }} />}
      <CardContent>
      <Stack direction={{ xs: "column", md: "row" }} justifyContent="space-between" alignItems={{ md: "center" }} spacing={2}>
        <Box><Typography variant="overline"><AutoAwesomeRounded fontSize="small" /> Drivers Hub Wrapped</Typography><Typography variant="h4">{pageTitle}</Typography></Box>
        <Stack direction={{ xs: "column", sm: "row" }} spacing={1} alignItems={{ sm: "center" }}>
          {!publicView && hasMemberProfile && <ButtonGroup variant="contained"><Button sx={scopeButton(scope === "driver")} startIcon={<PersonRounded />} onClick={() => setScope("driver")}>{tr.mine}</Button><Button sx={scopeButton(scope === "company")} startIcon={<BusinessRounded />} onClick={() => setScope("company")}>{tr.company}</Button></ButtonGroup>}
          {years.length > 0 && <Select size="small" value={year} onChange={event => setYear(event.target.value)}>{years.map(value => <MenuItem key={value} value={value}>{value}</MenuItem>)}</Select>}
        </Stack>
      </Stack>
      </CardContent>
    </Card>
    {!publicView && hasMemberProfile && scope === "driver" && <Stack direction="row" justifyContent="flex-end" alignItems="center" spacing={1} mb={1}><FormControlLabel sx={{ m: 0, color: "text.primary" }} control={<Switch size="small" sx={publicSwitch} checked={share.public} onChange={event => setPublic(event.target.checked)} />} label={tr.public} />{share.public && <Button size="small" variant="contained" sx={accentControl} startIcon={<ShareRounded />} onClick={shareWrapped}>{tr.share}</Button>}{shareStatus && <Chip size="small" color="success" label={shareStatus} role="status" />}</Stack>}
    {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
    {busy && <CircularProgress />}
    {!busy && !data && !error && <Alert severity="info">{tr.empty}</Alert>}
    {data && <WrappedView data={data} />}
  </Box>;
}

export default {
  id: "wrapped",
  routes: [
    { path: "/ext/wrapped", component: WrappedPage, requiresLogin: false },
    { path: "/ext/wrapped/shared/:token", component: () => <WrappedPage publicView />, requiresLogin: false },
  ],
  menu: [{ path: "/ext/wrapped", label: text().title, icon: <AutoAwesomeRounded />, requiresLogin: false }],
};
