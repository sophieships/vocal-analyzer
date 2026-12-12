// The saved analysis and the last usable live windows have different support.
// Keep their source visible and the measurements independent of personal bands.
export function speechDetails(
  iqr?: number | null,
  centroid?: number | null,
  duration?: number | null
) {
  const details = [];
  if (iqr != null && Number.isFinite(iqr) && iqr >= 0)
    details.push('Middle half of pitch spans ' + iqr.toFixed(1) + ' Hz.');
  if (centroid != null && Number.isFinite(centroid) && centroid > 0) {
    const support =
      duration != null && Number.isFinite(duration) && duration > 0
        ? ' across ' + duration.toFixed(2) + ' s'
        : '';
    details.push(
      'Estimated sibilant brightness (centroid) ' + Math.round(centroid) + ' Hz' + support + '.'
    );
  }
  return details.join(' ');
}
