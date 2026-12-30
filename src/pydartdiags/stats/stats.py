# SPDX-License-Identifier: Apache-2.0
from collections.abc import Iterable
from datetime import datetime, timedelta
from functools import wraps
import re
import numpy as np
import pandas as pd


def apply_to_phases_in_place(func):
    """
    Decorator to apply a function to both 'prior' and 'posterior' phases
    and modify the DataFrame in place.

    The decorated function should accept 'phase' as its first argument.
    """

    @wraps(func)
    def wrapper(df, *args, **kwargs):
        for phase in ["prior", "posterior"]:
            if f"{phase}_ensemble_spread" in df.columns:
                func(df, phase, *args, **kwargs)
        return df

    return wrapper


def apply_to_phases_by_type_return_df(func):
    """
    Decorator to apply a function to both 'prior' and 'posterior' phases and return a new DataFrame.

    The decorated function should accept 'phase' as its first argument and return a DataFrame.
    """

    @wraps(func)
    def wrapper(df, *args, **kwargs):
        results = []
        for phase in ["prior", "posterior"]:
            if f"{phase}_ensemble_mean" in df.columns:
                result = func(df, phase, *args, **kwargs)
                results.append(result)

        if not results:
            return (
                pd.DataFrame()
            )  # Return an empty DataFrame if no results are generated

        # Dynamically determine merge keys based on common columns
        common_columns = set(results[0].columns)
        for result in results[1:]:
            common_columns &= set(result.columns)

        # Exclude phase-specific columns from the merge keys
        phase_specific_columns = {
            f"{phase}_sq_err",
            f"{phase}_bias",
            f"{phase}_totalvar",
            f"{phase}_rmse",
            f"{phase}_totalspread",
        }
        merge_keys = list(common_columns - phase_specific_columns)

        if len(results) == 2:
            return pd.merge(results[0], results[1], on=merge_keys)
        else:
            return results[0]

    return wrapper


def apply_to_phases_by_obs(func):
    """
    Decorator to apply a function to both 'prior' and 'posterior' phases and return a new DataFrame.

    The decorated function should accept 'phase' as its first argument and return a DataFrame.
    """

    @wraps(func)
    def wrapper(df, *args, **kwargs):

        res_df = func(df, "prior", *args, **kwargs)
        if "posterior_ensemble_mean" in df.columns:
            posterior_df = func(df, "posterior", *args, **kwargs)
            res_df["posterior_rank"] = posterior_df["posterior_rank"]

        return res_df

    return wrapper


@apply_to_phases_by_obs
def calculate_rank(df, phase):
    """
    Calculate the rank of observations within an ensemble.

    Note:

        This function is decorated with @apply_to_phases_by_obs, which modifies its usage.
        You should call it as calculate_rank(df), and the decorator will automatically apply the
        function to all relevant phases (‘prior’ and ‘posterior’).

    This function takes a DataFrame containing ensemble predictions and observed values,
    adds sampling noise to the ensemble predictions, and calculates the rank of the observed
    value within the perturbed ensemble for each observation. The rank indicates the position
    of the observed value within the sorted ensemble values, with 1 being the lowest. If the
    observed value is larger than the largest ensemble member, its rank is set to the ensemble
    size plus one.

    Parameters:
        df (pd.DataFrame): A DataFrame with columns for rank, and observation type.

    Returns:
        DataFrame containing columns for 'rank' and observation 'type'.
    """
    column = f"{phase}_ensemble_member"
    ensemble_values = df.filter(regex=column).to_numpy().copy()
    std_dev = np.sqrt(df["obs_err_var"]).to_numpy()
    obsvalue = df["observation"].to_numpy()
    obstype = df["type"].to_numpy()
    ens_size = ensemble_values.shape[1]
    mean = 0.0  # mean of the sampling noise
    rank = np.zeros(obsvalue.shape[0], dtype=int)

    for obs in range(ensemble_values.shape[0]):
        sampling_noise = np.random.normal(mean, std_dev[obs], ens_size)
        ensemble_values[obs] += sampling_noise
        ensemble_values[obs].sort()
        for i, ens in enumerate(ensemble_values[obs]):
            if obsvalue[obs] <= ens:
                rank[obs] = i + 1
                break

        if rank[obs] == 0:  # observation is larger than largest ensemble member
            rank[obs] = ens_size + 1

    result_df = pd.DataFrame({"type": obstype, f"{phase}_rank": rank})

    return result_df


def mean_then_sqrt(x):
    """
    Calculates the mean of an array-like object and then takes the square root of the result.

    Parameters:
        arr (array-like): An array-like object (such as a list or a pandas Series).
                          The elements should be numeric.

    Returns:
        float: The square root of the mean of the input array.

    Raises:
        TypeError: If the input is not an array-like object containing numeric values.
         ValueError: If the input array is empty.
    """

    return np.sqrt(np.mean(x))


@apply_to_phases_in_place
def diag_stats(df, phase):
    """
    Calculate diagnostic statistics for a given phase and add them to the DataFrame.

    Note:
        This function is decorated with @apply_to_phases_in_place, which modifies its usage.
        You should call it as diag_stats(df), and the decorator will automatically apply the
        function to all relevant phases (‘prior’ and ‘posterior’) modifying the DataFrame
        in place.

    Args:
        df (pandas.DataFrame): The input DataFrame containing observation data and ensemble statistics.
            The DataFrame must include the following columns:

            - 'observation': The actual observation values.
            - 'obs_err_var': The variance of the observation error.
            - 'prior_ensemble_mean' and/or 'posterior_ensemble_mean': The mean of the ensemble.
            - 'prior_ensemble_spread' and/or 'posterior_ensemble_spread': The spread of the ensemble.

    Returns:
        None: The function modifies the DataFrame in place by adding the following columns:
            - 'prior_sq_err' and/or 'posterior_sq_err': The square error for the 'prior' and 'posterior' phases.
            - 'prior_bias' and/or 'posterior_bias': The bias for the 'prior' and 'posterior' phases.
            - 'prior_totalvar' and/or 'posterior_totalvar': The total variance for the 'prior' and 'posterior' phases.

    Notes:
        - Spread is the standard deviation of the ensemble.
        - The function modifies the input DataFrame by adding new columns for the calculated statistics.
    """
    pd.options.mode.copy_on_write = True

    # input from the observation sequence
    spread_column = f"{phase}_ensemble_spread"
    mean_column = f"{phase}_ensemble_mean"

    # Calculated from the observation sequence
    sq_err_column = f"{phase}_sq_err"
    bias_column = f"{phase}_bias"
    totalvar_column = f"{phase}_totalvar"

    df[sq_err_column] = (df[mean_column] - df["observation"]) ** 2
    df[bias_column] = df[mean_column] - df["observation"]
    df[totalvar_column] = df["obs_err_var"] + df[spread_column] ** 2


def bin_by_layer(df, levels, verticalUnit="pressure (Pa)"):
    """
    Bin observations by vertical layers and add 'vlevels' and 'midpoint' columns to the DataFrame.

    This function bins the observations in the DataFrame based on the specified vertical levels and adds two new columns:
    'vlevels', which represents the categorized vertical levels, and 'midpoint', which represents the midpoint of each
    vertical level bin. Only observations (row) with the specified vertical unit are binned.

    Args:
        df (pandas.DataFrame): The input DataFrame containing observation data.
                               The DataFrame must include the following columns:

                               - 'vertical': The vertical coordinate values of the observations.
                               - 'vert_unit': The unit of the vertical coordinate values.

        levels (list): A list of bin edges for the vertical levels.
        verticalUnit (str, optional): The unit of the vertical axis (e.g., 'pressure (Pa)'). Default is 'pressure (Pa)'.

    Returns:
        pandas.DataFrame: The input DataFrame with additional columns for the binned vertical levels and their midpoints:
                          - 'vlevels': The categorized vertical levels.
                          - 'midpoint': The midpoint of each vertical level bin.

    Notes:
        - The function modifies the input DataFrame by adding 'vlevels' and 'midpoint' columns.
        - The 'midpoint' values are calculated as half the midpoint of each vertical level bin.
    """
    pd.options.mode.copy_on_write = True
    df.loc[df["vert_unit"] == verticalUnit, "vlevels"] = pd.cut(
        df.loc[df["vert_unit"] == verticalUnit, "vertical"], levels, include_lowest=True
    )
    df.loc[:, "midpoint"] = df["vlevels"].apply(lambda x: x.mid)


def bin_by_time(df, time_value):
    """
    Bin observations by time and add 'time_bin' and 'time_bin_midpoint' columns to the DataFrame.
    The first bin starts 1 second before the minimum time value, so the minimum time is included in the
    first bin. The last bin is inclusive of the maximum time value.

    Args:
        df (pd.DataFrame): The input DataFrame containing a 'time' column.
        time_value (str): The width of each time bin (e.g., '3600S' for 1 hour).

    Returns:
        None: The function modifies the DataFrame in place by adding 'time_bin' and 'time_bin_midpoint' columns.
    """
    # Create time bins
    start = df["time"].min() - timedelta(seconds=1)
    end = df["time"].max()
    # Determine if the end time aligns with the bin boundary
    time_delta = pd.Timedelta(time_value)
    aligned_end = (pd.Timestamp(end) + time_delta).floor(time_value)

    time_bins = pd.date_range(
        start=start,
        end=aligned_end,
        freq=time_value,
    )

    df["time_bin"] = pd.cut(df["time"], bins=time_bins)

    # Calculate the midpoint of each time bin
    df["time_bin_midpoint"] = df["time_bin"].apply(
        lambda x: x.left + (x.right - x.left) / 2 if pd.notnull(x) else None
    )


@apply_to_phases_by_type_return_df
def grand_statistics(df, phase):
    """
    Calculate grand statistics (RMSE, bias, total spread) for each observation type and phase.

    This function assumes that diagnostic statistics (such as squared error, bias, and total variance)
    have already been computed by :func:`diag_stats` and are present in the DataFrame. It groups the data by observation
    type and computes the root mean square error (RMSE), mean bias, and total spread for the specified phase.

    Note:
        This function is decorated with @apply_to_phases_by_type_return_df, which modifies its usage
        You should call it as grand_statistics(df), and the decorator will automatically apply the function
        to all relevant phases ('prior' and 'posterior') and return a merged DataFrame.

    Args:
        df (pandas.DataFrame): The input DataFrame containing diagnostic statistics for observations.

    Returns:
        pandas.DataFrame: A DataFrame with columns:
            - 'type': The observation type.
            - '{phase}_rmse': The root mean square error for the phase.
            - '{phase}_bias': The mean bias for the phase.
            - '{phase}_totalspread': The total spread for the phase.
    """

    # assuming diag_stats has been called
    grand = (
        df.groupby(["type"], observed=False)
        .agg(
            {
                f"{phase}_sq_err": mean_then_sqrt,
                f"{phase}_bias": "mean",
                f"{phase}_totalvar": mean_then_sqrt,
            }
        )
        .reset_index()
    )

    grand.rename(columns={f"{phase}_sq_err": f"{phase}_rmse"}, inplace=True)
    grand.rename(columns={f"{phase}_totalvar": f"{phase}_totalspread"}, inplace=True)

    return grand


@apply_to_phases_by_type_return_df
def layer_statistics(df, phase):
    """
    Calculate statistics (RMSE, bias, total spread) for each observation type and vertical layer.

    This function assumes that diagnostic statistics (such as squared error, bias, and total variance)
    have already been computed with :func:`diag_stats` and are present in the DataFrame. It groups the data by
    vertical layer midpoint and observation type, and computes the root mean square error (RMSE),
    mean bias, and total spread for the specified phase for each vertical layer.

    Note:
        This function is decorated with @apply_to_phases_by_type_return_df, which modifies its usage
        You should call it as layer_statistics(df), and the decorator will automatically apply the function
        to all relevant phases ('prior' and 'posterior') and return a merged DataFrame.

    Args:
        df (pandas.DataFrame): The input DataFrame containing diagnostic statistics for observations.
        phase (str): The phase for which to calculate the statistics ('prior' or 'posterior').

    Returns:
        pandas.DataFrame: A DataFrame with columns:
            - 'midpoint': The midpoint of the vertical layer.
            - 'type': The observation type.
            - '{phase}_rmse': The root mean square error for the phase.
            - '{phase}_bias': The mean bias for the phase.
            - '{phase}_totalspread': The total spread for the phase.
            - 'vert_unit': The vertical unit.
            - 'vlevels': The categorized vertical level.
    """

    # assuming diag_stats has been called
    layer_stats = (
        df.groupby(["midpoint", "type"], observed=False)
        .agg(
            {
                f"{phase}_sq_err": mean_then_sqrt,
                f"{phase}_bias": "mean",
                f"{phase}_totalvar": mean_then_sqrt,
                "vert_unit": "first",
                "vlevels": "first",
            }
        )
        .reset_index()
    )

    layer_stats.rename(columns={f"{phase}_sq_err": f"{phase}_rmse"}, inplace=True)
    layer_stats.rename(
        columns={f"{phase}_totalvar": f"{phase}_totalspread"}, inplace=True
    )

    return layer_stats


@apply_to_phases_by_type_return_df
def time_statistics(df, phase):
    """
    Calculate time-based statistics (RMSE, bias, total spread) for each observation type and time bin.

    This function assumes that diagnostic statistics (such as squared error, bias, and total variance)
    have already been computed by :func:`diag_stats` and are present in the DataFrame. It groups the data
    by time bin midpoint and observation type, and computes the root mean square error (RMSE), mean bias,
    and total spread for the specified phase for each time bin.

    Note:
        This function is decorated with @apply_to_phases_by_type_return_df.
        You should call it as time_statistics(df), and the decorator will automatically apply the function
        to all relevant phases ('prior' and 'posterior') and return a merged DataFrame.

    Args:
        df (pandas.DataFrame): The input DataFrame containing diagnostic statistics for observations.
        phase (str): The phase for which to calculate the statistics ('prior' or 'posterior').

    Returns:
        pandas.DataFrame: A DataFrame with columns:
            - 'time_bin_midpoint': The midpoint of the time bin.
            - 'type': The observation type.
            - '{phase}_rmse': The root mean square error for the phase.
            - '{phase}_bias': The mean bias for the phase.
            - '{phase}_totalspread': The total spread for the phase.
            - 'time_bin': The time bin interval.
            - 'time': The first time value in the bin.
    """
    # Assuming diag_stats has been called
    time_stats = (
        df.groupby(["time_bin_midpoint", "type"], observed=False)
        .agg(
            {
                f"{phase}_sq_err": mean_then_sqrt,
                f"{phase}_bias": "mean",
                f"{phase}_totalvar": mean_then_sqrt,
                "time_bin": "first",
                "time": "first",
            }
        )
        .reset_index()
    )

    time_stats.rename(columns={f"{phase}_sq_err": f"{phase}_rmse"}, inplace=True)
    time_stats.rename(
        columns={f"{phase}_totalvar": f"{phase}_totalspread"}, inplace=True
    )

    return time_stats


def possible_vs_used(df):
    """
    Calculates the count of possible vs. used observations by type.

    This function takes a DataFrame containing observation data, including a 'type' column for the observation
    type and an 'observation' column. The number of used observations ('used'), is the total number
    of assimilated observations (as determined by the `select_used_qcs` function).
    The result is a DataFrame with each observation type, the count of possible observations, and the count of
    used observations.

    Returns:
        pd.DataFrame: A DataFrame with three columns: 'type', 'possible', and 'used'. 'type' is the observation type,
        'possible' is the count of all observations of that type, and 'used' is the count of observations of that type
        that passed quality control checks.
    """
    possible = df.groupby("type")["observation"].count()
    possible.rename("possible", inplace=True)

    used_qcs = select_used_qcs(df).groupby("type")["observation"].count()
    used = used_qcs.reindex(possible.index, fill_value=0)
    used.rename("used", inplace=True)

    return pd.concat([possible, used], axis=1).reset_index()


def possible_vs_used_by_layer(df):
    """
    Calculates the count of possible vs. used observations by type and vertical level.
    """
    possible = df.groupby(["type", "midpoint"], observed=False)["type"].count()
    possible.rename("possible", inplace=True)

    used_qcs = (
        select_used_qcs(df)
        .groupby(["type", "midpoint"], observed=False)["type"]
        .count()
    )

    used = used_qcs.reindex(possible.index, fill_value=0)
    used.rename("used", inplace=True)

    return pd.concat([possible, used], axis=1).reset_index()


def select_used_qcs(df):
    """
    Select rows from the DataFrame where the observation was used.
    Includes observations for which the posterior forward observation operators failed.

    Returns:
        pandas.DataFrame: A DataFrame containing only the rows with a DART quality control flag 0 or 2.
    """
    return df[(df["DART_quality_control"] == 0) | (df["DART_quality_control"] == 2)]


def possible_vs_used_by_time(df):
    """
    Calculates the count of possible vs. used observations by type and time bin.

    Args:
        df (pd.DataFrame): The input DataFrame containing observation data.
                           The DataFrame must include:

                           - 'type': The observation type.
                           - 'time_bin_midpoint': The midpoint of the time bin.
                           - 'observation': The observation values.
                           - 'DART_quality_control': The quality control flag.

    Returns:
        pd.DataFrame: A DataFrame with the following columns:
                      - 'time_bin_midpoint': The midpoint of the time bin.
                      - 'type': The observation type.
                      - 'possible': The count of all observations in the time bin.
                      - 'used': The count of observations in the time bin that passed quality control checks.
    """
    # Count all observations (possible) grouped by time_bin_midpoint and type
    possible = df.groupby(["time_bin_midpoint", "type"], observed=False)["type"].count()
    possible.rename("possible", inplace=True)

    # Count used observations (QC=0 or QC=2) grouped by time_bin_midpoint and type
    used_qcs = (
        select_used_qcs(df)
        .groupby(["time_bin_midpoint", "type"], observed=False)["type"]
        .count()
    )
    used = used_qcs.reindex(possible.index, fill_value=0)
    used.rename("used", inplace=True)

    # Combine possible and used into a single DataFrame
    return pd.concat([possible, used], axis=1).reset_index()


_VALID_PHASES = ("prior", "posterior")
_ENSEMBLE_STAT_SUFFIXES = (
    "ensemble_mean",
    "ensemble_spread",
    "sq_err",
    "bias",
    "totalvar",
    "rmse",
    "totalspread",
    "rank",
)


def _extract_dataframe(obs_seq):
    """Return a DataFrame from either a DataFrame or an ObsSequence-like object."""
    if isinstance(obs_seq, pd.DataFrame):
        return obs_seq
    df = getattr(obs_seq, "df", None)
    if isinstance(df, pd.DataFrame):
        return df
    raise TypeError(
        "Expected a pandas DataFrame or an ObsSequence object with a DataFrame 'df' attribute."
    )


def _validate_phase(phase):
    """Validate that phase is either 'prior' or 'posterior'."""
    if phase not in _VALID_PHASES:
        raise ValueError(f"Invalid phase {phase!r}. Expected one of {_VALID_PHASES}.")


def _filter_rows(df, obs_type=None, used_only=False):
    """Optionally filter observation rows by DART QC usage and observation type."""
    filtered = df
    if used_only:
        if "DART_quality_control" not in filtered.columns:
            raise ValueError(
                "Column 'DART_quality_control' is required when used_only=True."
            )
        filtered = select_used_qcs(filtered)

    if obs_type is not None:
        if "type" not in filtered.columns:
            raise ValueError("Column 'type' is required when filtering by obs_type.")
        if isinstance(obs_type, (str, bytes)) or not isinstance(obs_type, Iterable):
            filtered = filtered[filtered["type"] == obs_type]
        else:
            filtered = filtered[filtered["type"].isin(list(obs_type))]

    return filtered


def _resolve_include_columns(df, selected_columns, include_columns):
    """Prepend validated extra columns without introducing duplicates."""
    if include_columns is None:
        return list(selected_columns)

    if isinstance(include_columns, (str, bytes)) or not isinstance(
        include_columns, Iterable
    ):
        extra = [include_columns]
    else:
        extra = list(include_columns)

    missing = [col for col in extra if col not in df.columns]
    if missing:
        raise ValueError(f"Columns not found in DataFrame: {missing}")

    return list(dict.fromkeys([*extra, *selected_columns]))


def get_ensemble_members(
    obs_seq,
    phase="prior",
    obs_type=None,
    used_only=False,
    include_columns=None,
):
    """
    Extract ensemble member columns for a single assimilation phase as a DataFrame.

    Returns a copy of the columns matching ``{phase}_ensemble_member_<n>`` (or
    ``{phase}_ensemble_member<n>``), sorted numerically by member index so custom
    ensemble statistics (e.g. medians, quantiles, spread, or CRPS) can be computed
    directly without manually filtering columns.

    Args:
        obs_seq (ObsSequence or pandas.DataFrame): Input observation sequence or
            its underlying DataFrame.
        phase (str, optional): Assimilation phase to extract, either ``'prior'`` or
            ``'posterior'``. Default is ``'prior'``.
        obs_type (str, int, or Iterable, optional): Observation type (or iterable of
            types, including negative integers for identity observations) to filter
            rows by. Default is ``None`` (all observation types).
        used_only (bool, optional): If ``True``, keep only observations with
            ``DART_quality_control`` equal to 0 or 2 via :func:`select_used_qcs`.
            Default is ``False``.
        include_columns (str or Iterable of str, optional): Additional columns from
            the DataFrame (such as ``'observation'`` or ``'type'``) to prepend to
            the returned DataFrame. Default is ``None``.

    Returns:
        pandas.DataFrame: A new DataFrame containing the requested ensemble member
        columns (and any ``include_columns``), preserving the original row index.

    Raises:
        TypeError: If ``obs_seq`` is neither a DataFrame nor an ObsSequence.
        ValueError: If ``phase`` is invalid, no ensemble member columns exist for
            that phase, or requested filter/extra columns are missing.
    """
    df = _extract_dataframe(obs_seq)
    _validate_phase(phase)

    pattern = re.compile(rf"^{phase}_ensemble_member_?(\d+)$")
    matched = []
    for col in df.columns:
        match = pattern.match(str(col))
        if match:
            matched.append((int(match.group(1)), col))

    if not matched:
        raise ValueError(f"No {phase} ensemble member columns found in DataFrame.")

    matched.sort(key=lambda item: (item[0], str(item[1])))
    member_cols = [col for _, col in matched]

    columns = _resolve_include_columns(df, member_cols, include_columns)
    filtered = _filter_rows(df, obs_type=obs_type, used_only=used_only)
    return filtered[columns].copy()


def get_ensemble_stats(
    obs_seq,
    phase=None,
    obs_type=None,
    used_only=False,
    include_columns=None,
):
    """
    Extract ensemble summary and diagnostic statistic columns as a DataFrame.

    Selects any available phase-prefixed ensemble statistics columns present in the
    observation sequence DataFrame, including ``ensemble_mean``,
    ``ensemble_spread``, ``sq_err``, ``bias``, ``totalvar``, ``rmse``,
    ``totalspread``, and ``rank``.

    Args:
        obs_seq (ObsSequence or pandas.DataFrame): Input observation sequence or
            its underlying DataFrame.
        phase (str or None, optional): Assimilation phase to extract (``'prior'`` or
            ``'posterior'``). If ``None``, returns available statistics columns for
            both phases. Default is ``None``.
        obs_type (str, int, or Iterable, optional): Observation type (or iterable of
            types) to filter rows by. Default is ``None``.
        used_only (bool, optional): If ``True``, keep only observations with
            ``DART_quality_control`` equal to 0 or 2 via :func:`select_used_qcs`.
            Default is ``False``.
        include_columns (str or Iterable of str, optional): Additional columns from
            the DataFrame to prepend to the returned DataFrame. Default is ``None``.

    Returns:
        pandas.DataFrame: A new DataFrame containing the matching ensemble
        statistics columns (and any ``include_columns``), preserving the original
        row index.

    Raises:
        TypeError: If ``obs_seq`` is neither a DataFrame nor an ObsSequence.
        ValueError: If ``phase`` is invalid, no matching statistics columns exist,
            or requested filter/extra columns are missing.
    """
    df = _extract_dataframe(obs_seq)
    if phase is None:
        phases = _VALID_PHASES
    else:
        _validate_phase(phase)
        phases = (phase,)

    stat_cols = [
        f"{p}_{suffix}"
        for p in phases
        for suffix in _ENSEMBLE_STAT_SUFFIXES
        if f"{p}_{suffix}" in df.columns
    ]

    if not stat_cols:
        if phase is None:
            raise ValueError("No ensemble statistics columns found in DataFrame.")
        raise ValueError(f"No {phase} ensemble statistics columns found in DataFrame.")

    columns = _resolve_include_columns(df, stat_cols, include_columns)
    filtered = _filter_rows(df, obs_type=obs_type, used_only=used_only)
    return filtered[columns].copy()
