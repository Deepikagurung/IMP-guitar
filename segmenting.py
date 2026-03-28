import pandas as pd
import json
import os
import glob

# --- Configuration ---
data_root = 'data'
output_root = 'combineddata_1s_padding'  # Output folder for segmented CSVs
padding_ms = 1000 # 1000 milliseconds padding before and after events

# --- Get all participant folders ---
# This looks at every sub-folder inside the 'data' directory
participants = [f for f in os.listdir(data_root) if os.path.isdir(os.path.join(data_root, f))]

print(f"Found {len(participants)} participants: {participants}")

for participant_id in participants:
    print(f"\n--- Processing: {participant_id} ---")
    
    base_data_dir = os.path.join(data_root, participant_id)
    output_dir = os.path.join(output_root, participant_id)
    
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    # 1. Dynamic File Discovery
    # We look for biosensing2_..._EIS.csv and the all-data.json file
    eis_files = glob.glob(os.path.join(base_data_dir, '*biosensing2*EIS.csv'))
    json_files = glob.glob(os.path.join(base_data_dir, '*all-data.json'))

    if not eis_files or not json_files:
        print(f"Skipping {participant_id}: Missing EIS or JSON file.")
        continue

    # Load the first match found
    df_eis = pd.read_csv(eis_files[0]).sort_values('timestamp_ms')
    with open(json_files[0], 'r') as f:
        meta = json.load(f)

    # 2. Extract Events
    study = meta.get('study', {})
    all_events = []

    def add_event(ts, phase, event_type, sub_label=None, chord=None, trial=None):
        if ts:
            all_events.append({
                'timestamp_ms': ts, 'phase_name': phase, 'event_type': event_type,
                'sub_label': sub_label, 'chord': chord, 'trial': trial
            })

    # Strumming
    for r in study.get('strumming', {}).get('records', []):
        ts = r.get('cuedAt') or r.get('completedAt')
        add_event(ts, 'strumming', 'cue', chord='Strum')

    # Calibration & Effort
    for phase in ['calibration', 'effort']:
        for r in study.get(phase, {}).get('records', []):
            add_event(r.get('startedAt'), phase, 'trial_start', chord=r.get('chord'), trial=r.get('trialIndex'))
            add_event(r.get('endedAt'), phase, 'trial_end', chord=r.get('chord'), trial=r.get('trialIndex'))

    # Experiment
    for r in study.get('experiment', {}).get('records', []):
        c, t = r.get('chord'), r.get('trialIndex')
        add_event(r.get('formStartedAt'), 'experiment', 'sub_trial', 'Form', c, t)
        add_event(r.get('holdStartedAt'), 'experiment', 'sub_trial', 'Hold', c, t)
        add_event(r.get('releaseStartedAt'), 'experiment', 'sub_trial', 'Release', c, t)
        add_event(r.get('endedAt'), 'experiment', 'sub_trial', 'End', c, t)

    # 3. Synchronize and Save
    if not all_events:
        print(f"Skipping {participant_id}: No events found in JSON.")
        continue

    df_events = pd.DataFrame(all_events).sort_values('timestamp_ms')
    
    # Merge events with EIS to find time bounds
    synced_df = pd.merge_asof(
        df_events, df_eis, on='timestamp_ms', 
        direction='nearest', tolerance=100 
    )

    phases = synced_df['phase_name'].unique()

    for phase in phases:
        if pd.isna(phase): continue
        
        phase_events = synced_df[synced_df['phase_name'] == phase]
        if not phase_events.empty:
            start_t = phase_events['timestamp_ms'].min() - padding_ms
            end_t = phase_events['timestamp_ms'].max() + padding_ms
            
            segmented_data = df_eis[
                (df_eis['timestamp_ms'] >= start_t) & (df_eis['timestamp_ms'] <= end_t)
            ].copy()
            
            segmented_data['phase'] = phase
            segmented_data['participant'] = participant_id
            
            file_name = f"{participant_id}_{phase}_segmented.csv"
            segmented_data.to_csv(os.path.join(output_dir, file_name), index=False)

    print(f"Successfully processed {participant_id}")

print("\nBatch processing complete! Check the 'combineddata' folder.")