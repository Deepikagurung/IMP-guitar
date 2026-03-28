import pandas as pd
import json
import matplotlib.pyplot as plt
import os
import glob

# --- CONFIGURATION ---
data_root = 'data'
combined_root = 'combineddata'  

def get_choice(options, prompt):
    print(f"\n{prompt}")
    for i, opt in enumerate(options, 1):
        print(f"{i}. {opt}")
    while True:
        try:
            choice = int(input("Selection (number): "))
            if 1 <= choice <= len(options):
                return options[choice-1]
        except ValueError:
            pass
        print("Invalid selection. Please try again.")

# 1. Choose Participant
participants = [f for f in os.listdir(combined_root) if os.path.isdir(os.path.join(combined_root, f))]
if not participants:
    print("No folders found in combineddata!")
    exit()

participant_id = get_choice(participants, "Select a Participant:")

# 2. Choose Phase
phases = ['experiment', 'effort', 'strumming']
phase_choice = get_choice(phases, f"Select a Phase for {participant_id}:")

# 3. Path Discovery
base_data_dir = os.path.join(data_root, participant_id)
eis_raw_files = glob.glob(os.path.join(base_data_dir, '*biosensing2*EIS.csv'))
json_files = glob.glob(os.path.join(base_data_dir, '*all-data.json'))
segmented_file = os.path.join(combined_root, participant_id, f"{participant_id}_{phase_choice}_segmented.csv")

if not eis_raw_files or not json_files or not os.path.exists(segmented_file):
    print(f"\nError: Missing files for {participant_id} - {phase_choice}.")
    exit()

# 4. Load Data
df_eis = pd.read_csv(eis_raw_files[0]).sort_values('timestamp_ms')
with open(json_files[0], 'r') as f:
    meta = json.load(f)
df_plot = pd.read_csv(segmented_file)

# 5. Extract Events based on Phase
all_events = []
study = meta.get('study', {})

if phase_choice == 'effort':
    recs = study.get('effort', {}).get('records', [])
    
    # Participant-specific config
    if participant_id == 'p02':
        rest_duration = 2000
    else:
        rest_duration = 5000
        
    effort_config = {
        "FORM NORMAL": 5000, 
        "RAMP TO HARD": 5000, 
        "RAMP TO LIGHT": 5000, 
        "REST": rest_duration
    }
    
    for r in recs:
        curr_ts = r.get('startedAt')
        trial_idx = r.get('trialIndex')
        chord = r.get('chord')
        all_events.append({'timestamp_ms': curr_ts, 'sub_label': 'Start', 'chord': chord, 'trial': trial_idx})
        for stage_name, duration in effort_config.items():
            curr_ts += duration
            all_events.append({'timestamp_ms': curr_ts, 'sub_label': stage_name, 'chord': chord, 'trial': trial_idx})

elif phase_choice == 'experiment':
    recs = study.get('experiment', {}).get('records', [])
    for r in recs:
        c, t = r.get('chord'), r.get('trialIndex')
        all_events.append({'timestamp_ms': r.get('formStartedAt'), 'sub_label': 'Form', 'chord': c, 'trial': t})
        all_events.append({'timestamp_ms': r.get('holdStartedAt'), 'sub_label': 'Hold', 'chord': c, 'trial': t})
        all_events.append({'timestamp_ms': r.get('releaseStartedAt'), 'sub_label': 'Release', 'chord': c, 'trial': t})
        all_events.append({'timestamp_ms': r.get('endedAt'), 'sub_label': 'End', 'chord': c, 'trial': t})

elif phase_choice == 'strumming':
    recs = study.get('strumming', {}).get('records', []).copy()
    for r in recs:
        ts = r.get('cuedAt') or r.get('completedAt')
        if ts: all_events.append({'timestamp_ms': ts, 'sub_label': 'Beat', 'bpm': r.get('bpm')})

# Sync events
df_events = pd.DataFrame(all_events).sort_values('timestamp_ms')
synced_df = pd.merge_asof(df_events, df_eis, on='timestamp_ms', direction='nearest', tolerance=100)

# 6. Plotting Logic
t_min, t_max = df_plot['timestamp_ms'].min(), df_plot['timestamp_ms'].max()
fig, axes = plt.subplots(4, 1, figsize=(16, 10), sharex=True)
mag_cols = ['mag1', 'mag2', 'mag3', 'mag4']

# --- NEW VIBRANT STYLING ---
chord_colors = {'Am': '#3498DB', 'G': '#27AE60', 'C': '#F1C40F', 'D': '#E67E22', 'E': '#9B59B6'}
state_colors = {'Form': '#E67E22', 'Hold': '#27AE60', 'Release': '#C0392B', 'Beat': '#8E44AD'}
effort_stage_colors = {
    'FORM NORMAL': '#27AE60',   # Strong Green
    'RAMP TO HARD': '#E74C3C',  # Strong Red
    'RAMP TO LIGHT': '#2980B9', # Strong Blue
    'REST': '#FFFFFF'           # Pure White
}

for i, col in enumerate(mag_cols):
    ax = axes[i]
    ax.plot(df_plot['timestamp_ms'], df_plot[col], color='black', alpha=0.8, linewidth=1)
    ax.set_ylabel(col.upper(), fontweight='bold')
    
    relevant_markers = synced_df[(synced_df['timestamp_ms'] >= t_min) & (synced_df['timestamp_ms'] <= t_max)]

    if 'trial' in relevant_markers.columns:
        for t_id in relevant_markers['trial'].unique():
            t_data = relevant_markers[relevant_markers['trial'] == t_id].sort_values('timestamp_ms')
            
            if phase_choice == 'effort':
                for j in range(len(t_data) - 1):
                    m_start, m_end = t_data.iloc[j], t_data.iloc[j+1]
                    color = effort_stage_colors.get(m_start['sub_label'], '#D5DBDB')
                    ax.axvspan(m_start['timestamp_ms'], m_end['timestamp_ms'], color=color, alpha=0.5)
                    if i == 0:
                        mid = (m_start['timestamp_ms'] + m_end['timestamp_ms']) / 2
                        ax.text(mid, ax.get_ylim()[1], m_start['sub_label'], ha='center', va='bottom', fontsize=8, fontweight='bold')
            else:
                start, end = t_data['timestamp_ms'].min(), t_data['timestamp_ms'].max()
                chord_name = t_data['chord'].iloc[0]
                ax.axvspan(start, end, color=chord_colors.get(chord_name, '#ABB2B9'), alpha=0.25)
                if i == 0:
                    ax.text((start+end)/2, ax.get_ylim()[1], f"{chord_name} (T{int(t_id)})", ha='center', va='bottom', fontweight='bold')

    for _, marker in relevant_markers.iterrows():
        label = marker['sub_label']
        ax.axvline(x=marker['timestamp_ms'], color=state_colors.get(label, '#2E86C1'), linestyle='--', alpha=0.7)

# --- INTERACTIVE SELECTION & SAVING ---
selected_points = []
output_dir = os.path.join(combined_root, participant_id, f"sub_plots_{phase_choice}_Segmented")
os.makedirs(output_dir, exist_ok=True)

cursors = [ax.axvline(t_min, color='red', linestyle='-', alpha=0, zorder=10, linewidth=2) for ax in axes]

def onclick(event):
    if event.inaxes:
        ts = event.xdata
        selected_points.append(ts)
        for line in cursors:
            line.set_xdata([ts, ts])
            line.set_alpha(1)
        fig.canvas.draw()

        if len(selected_points) == 2:
            start, end = sorted(selected_points)
            mask = (df_plot['timestamp_ms'] >= start) & (df_plot['timestamp_ms'] <= end)
            sub_df = df_plot.loc[mask]
            
            if not sub_df.empty:
                base_name = f"{participant_id}_{phase_choice}_{int(start)}"
                sub_df.to_csv(os.path.join(output_dir, f"{base_name}.csv"), index=False)
                
                orig_xlim = axes[0].get_xlim()
                for ax in axes: ax.set_xlim(start, end)
                plt.savefig(os.path.join(output_dir, f"{base_name}.png"))
                for ax in axes: ax.set_xlim(orig_xlim)
                fig.canvas.draw()
                print(f"---> Saved: {base_name}")
            selected_points.clear()

fig.canvas.mpl_connect('button_press_event', onclick)
plt.suptitle(f"{phase_choice.upper()} Analysis: {participant_id}", fontsize=16, fontweight='bold')
plt.xlabel("Time (ms)")
plt.tight_layout()
plt.show()