import streamlit as st
import chess.pgn
import pandas as pd
import plotly.express as px
import io
from stockfish import Stockfish

st.title("Clock Critic: Time vs. Sharpness Analyzer")
st.write("Upload a PGN file (with clock times) to see where you wasted time or rushed critical decisions.")

def parse_eval(move_info):
    if move_info["Mate"] is not None:
        return 10000 if move_info["Mate"] > 0 else -10000
    return move_info["Centipawn"]

uploaded_file = st.file_uploader("Upload your PGN file", type=["pgn"])

if uploaded_file is not None:
    st.info("Analyzing game with Stockfish... This might take a few seconds.")
    
    pgn_text = io.StringIO(uploaded_file.getvalue().decode("utf-8"))
    game = chess.pgn.read_game(pgn_text)
    
    if game is not None:
        stockfish = Stockfish(path="C:\\Users\\javin\\Java-Projects\\stockfish\\stockfish-windows-x86-64-avx2.exe", depth=12)
        
        w_title = game.headers.get("WhiteTitle", "")
        b_title = game.headers.get("BlackTitle", "")
        w_name = game.headers.get("White", "Unknown")
        b_name = game.headers.get("Black", "Unknown")
        
        w_label = f"{w_title + ' ' if w_title else ''}{w_name} (White)"
        b_label = f"{b_title + ' ' if b_title else ''}{b_name} (Black)"
        
        Wprevclock, Wclock = 0.0, 0.0
        Bprevclock, Bclock = 0.0, 0.0
        count = 0
        move_data = []

        for node in game.mainline():
            count += 1
            
            parent_fen = node.parent.board().fen()
            stockfish.set_fen_position(parent_fen)
            top_moves = stockfish.get_top_moves(3)
            
            best_eval = 0
            sharpness = 0.0
            played_eval = None
            
            if len(top_moves) >= 1:
                best_eval = parse_eval(top_moves[0])
            
            if len(top_moves) >= 3:
                eval3 = parse_eval(top_moves[2])
                sharpness = abs(best_eval - eval3) / 100.0
            elif len(top_moves) == 2:
                eval2 = parse_eval(top_moves[1])
                sharpness = abs(best_eval - eval2) / 100.0

            played_uci = node.move.uci()
            for tm in top_moves:
                if tm["Move"] == played_uci:
                    played_eval = parse_eval(tm)
                    break
                    
            if played_eval is None:
                child_fen = node.board().fen()
                stockfish.set_fen_position(child_fen)
                opp_top = stockfish.get_top_moves(1)
                if len(opp_top) > 0:
                    played_eval = -parse_eval(opp_top[0])
                else:
                    played_eval = best_eval
                    
            eval_drop = (best_eval - played_eval) / 100.0
            
            if eval_drop <= 0.1:
                move_quality = "Best/Good"
            elif eval_drop <= 1.0:
                move_quality = "Inaccuracy"
            elif eval_drop <= 3.0:
                move_quality = "Mistake"
            else:
                move_quality = "Blunder"

            if count % 2 != 0:
                Wclock = node.clock()
                if Wclock is not None:
                    if Wprevclock == 0.0: Wprevclock = Wclock
                    Wdelta = Wprevclock - Wclock
                    time_left = Wprevclock
                    Wprevclock = Wclock
                    move_data.append({"ply": count, "player": w_label, "move": node.san(), "time_spent": Wdelta, "time_left": time_left, "sharpness": sharpness, "quality": move_quality})
            else:
                Bclock = node.clock()
                if Bclock is not None:
                    if Bprevclock == 0.0: Bprevclock = Bclock
                    Bdelta = Bprevclock - Bclock
                    time_left = Bprevclock
                    Bprevclock = Bclock
                    move_data.append({"ply": count, "player": b_label, "move": node.san(), "time_spent": Bdelta, "time_left": time_left, "sharpness": sharpness, "quality": move_quality})

        df = pd.DataFrame(move_data)
        
        tc_header = game.headers.get("TimeControl", "")
        base_time, inc = 600, 0
        if "+" in tc_header:
            parts = tc_header.split("+")
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                base_time = int(parts[0])
                inc = int(parts[1])
        elif tc_header.isdigit():
            base_time = int(tc_header)
            
        default_tt = max(10.0, (base_time * 0.05) + (inc * 2.0))
        default_tt = float(round(default_tt / 5.0) * 5.0)
        if default_tt < 10.0: default_tt = 10.0

        st.success("Analysis Complete!")
        st.subheader(f"Analytics: {w_label} vs {b_label}")
        
        avg_time = df["time_spent"].mean()
        avg_sharpness = df["sharpness"].mean()

        col1, col2, col3, col4 = st.columns(4)
        with col1:
            player_filter = st.radio("Player Filter", ["Both", w_label, b_label], horizontal=True)
        with col2:
            tt_threshold = st.number_input("Time Trouble under (sec):", min_value=0.0, value=default_tt, step=5.0)
        with col3:
            min_time = st.number_input("Hide moves under (sec):", min_value=0.0, max_value=float(df["time_spent"].max()), value=0.0, step=1.0)
        with col4:
            min_sharp = st.number_input("Hide sharpness under:", min_value=0.0, max_value=float(df["sharpness"].max()), value=0.0, step=0.5)

        report_df = df.copy()
        if player_filter != "Both":
            report_df = report_df[report_df["player"] == player_filter]
            
        report_df['context'] = report_df['time_left'].apply(lambda x: '⏰ Time Scramble' if x <= tt_threshold else 'Normal')

        st.divider()
        st.subheader("At a Glance: The Coach's Report")
        m_col1, m_col2, m_col3, m_col4 = st.columns(4)
        
        true_tilt = report_df[(report_df['sharpness'] > avg_sharpness) & (report_df['time_spent'] < avg_time) & (report_df['quality'].isin(['Mistake', 'Blunder'])) & (report_df['context'] == 'Normal')]
        m_col1.metric("True Tilt Moves", len(true_tilt), help="Fast mistakes in sharp positions with plenty of time on the clock.")
        
        time_scrambles = report_df[(report_df['quality'].isin(['Mistake', 'Blunder', 'Inaccuracy'])) & (report_df['context'] == '⏰ Time Scramble')]
        m_col2.metric("Time Scramble Errors", len(time_scrambles), help="Errors made under extreme time pressure.")
        
        time_leaks = report_df[(report_df['sharpness'] < avg_sharpness) & (report_df['time_spent'] > avg_time)]
        if not time_leaks.empty:
            worst_leak = time_leaks.loc[time_leaks['time_spent'].idxmax()]
            leak_text = f"Ply {worst_leak['ply']} ({worst_leak['time_spent']:.1f}s)"
        else:
            leak_text = "Clean Clock!"
        m_col3.metric("Biggest Time Leak", leak_text, help="Longest time spent on a non-critical position.")
        
        prep_moves = report_df[(report_df['sharpness'] > avg_sharpness) & (report_df['time_spent'] < avg_time) & (report_df['quality'] == 'Best/Good')]
        m_col4.metric("Deep Prep / Instincts", len(prep_moves), help="Sharp positions played instantly and perfectly.")
        st.divider()

        filtered_df = report_df.copy()
        filtered_df = filtered_df[filtered_df["time_spent"] >= min_time]
        filtered_df = filtered_df[filtered_df["sharpness"] >= min_sharp]

        color_map = {w_label: "#e2e8f0", b_label: "#ef4444"}
        sym_map = {"Best/Good": "circle", "Inaccuracy": "diamond", "Mistake": "triangle-up", "Blunder": "x"}

        fig = px.scatter(
            filtered_df, 
            x="sharpness", 
            y="time_spent", 
            color="player",
            symbol="quality",
            hover_data=["ply", "move", "quality", "time_left", "context"], 
            labels={
                "sharpness": "Position Sharpness (3-Move Delta)", 
                "time_spent": "Time Spent (seconds)",
                "player": "Player",
                "quality": "Move Quality",
                "time_left": "Time Remaining",
                "context": "Clock Context"
            },
            color_discrete_map=color_map,
            symbol_map=sym_map,
            opacity=0.7 
        )
        
        fig.add_hline(y=avg_time, line_dash="dash", line_color="red", opacity=0.5)
        fig.add_vline(x=avg_sharpness, line_dash="dash", line_color="blue", opacity=0.5)
        
        fig.add_annotation(x=0, y=avg_time, text=f"Avg Time: {avg_time:.1f}s", showarrow=False, yshift=10)
        fig.add_annotation(x=avg_sharpness, y=0, text=f"Avg Sharp: {avg_sharpness:.2f}", showarrow=False, xshift=55)

        fig.update_layout(xaxis_rangemode="tozero", yaxis_rangemode="tozero")
        
        st.plotly_chart(fig, use_container_width=True)
        
        with st.expander("View Raw Data"):
            st.dataframe(filtered_df)
    else:
        st.error("Could not read the PGN game.")

st.divider()
st.header("FAQ & Player Guide")

with st.expander("What exactly is 'Sharpness' (Stockfish Delta)?"):
    st.write("""
    Standard engine analysis tells you if a position is winning or losing. **Sharpness** tells you how critical the position is. 
    
    We configure Stockfish to look at the top three moves in any given position. The Sharpness is the mathematical difference (delta) between the best move and the 3rd best move. 
    * **Low Sharpness (0.0 - 0.5):** The position is quiet, highly theoretical, or features forced recaptures. Multiple moves maintain a similar evaluation.
    * **High Sharpness (1.5+):** The position is incredibly volatile. Finding the absolute best move is required; playing an alternative might immediately lose the game.
    """)

with st.expander("How do I read the Quadrant Graph?"):
    st.write("""
    The red and blue dashed lines represent your average time spent and average position sharpness for the entire game. This divides your performance into four distinct psychological quadrants:
    
    * **Top-Right (The Sweet Spot):** High Time, High Sharpness. You accurately identified a critical moment on the board and invested the necessary clock time to calculate deep variations.
    * **Bottom-Left (Standard Play):** Low Time, Low Sharpness. You blitzed out known opening theory, forced recaptures, or obvious developing moves. 
    * **Top-Left (The Time Leak):** High Time, Low Sharpness. **Red Flag.** You are burning your clock staring at sterile positions, overcomplicating simple choices, or doubting your intuition on obvious moves. 
    * **Bottom-Right (The Danger Zone):** Low Time, High Sharpness. If this dot is a Cross or Triangle, you rushed a critical decision and blundered. If the dot says **'Time Scramble'** when you hover over it, you simply ran out of clock. However, if you had plenty of time and played a blunder anyway, this is **True Tilt**. (If this dot is a Circle, you played a critical position perfectly and instantly, indicating excellent preparation).
    """)
    
with st.expander("What do the shapes mean?"):
    st.write("""
    The shape of the dot represents the quality of the move played, determined by how much the evaluation dropped compared to the engine's absolute best move:
    * **Circle (Best/Good):** The move was within 0.1 pawns of the absolute best engine move.
    * **Diamond (Inaccuracy):** The move lost between 0.1 and 1.0 pawns in evaluation.
    * **Triangle (Mistake):** The move lost between 1.0 and 3.0 pawns in evaluation.
    * **Cross (Blunder):** The move lost more than 3.0 pawns in evaluation.
    """)

with st.expander("Why is the app telling me 'No clock times'?"):
    st.write("""
    By default, Lichess and Chess.com export standard PGNs that only contain the moves (e.g., `1. e4 e5`). To use the Clock Critic, your PGN must contain clock comments. 
    
    When downloading your game from a chess platform, ensure you explicitly check the box that says **"Include clock times"** or **"Download with times"** so the PGN includes the `[%clk ...]` data.
    """)