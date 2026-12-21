use vocal_core::ring_buffer::{FramePosition, FrameScheduler, MonoRingBuffer};

#[test]
fn the_buffer_wraps_and_returns_samples_in_order() {
    // 10 Hz for 0.5 s holds five samples.
    let mut buffer = MonoRingBuffer::new(10, 0.5).unwrap();
    assert_eq!(buffer.capacity_samples(), 5);
    buffer.append(&[1.0, 2.0, 3.0], 0.0).unwrap();
    buffer.append(&[4.0, 5.0, 6.0, 7.0], 0.3).unwrap();
    assert_eq!(buffer.size(), 5);
    assert_eq!(buffer.total_samples_written(), 7);
    assert_eq!(buffer.duration_s(), 0.5);
    assert_eq!(buffer.latest(0.3).unwrap(), vec![5.0, 6.0, 7.0]);
    assert_eq!(buffer.latest_samples(9), vec![3.0, 4.0, 5.0, 6.0, 7.0]);
}

#[test]
fn window_ending_at_counts_absolute_samples_and_clips_to_what_is_stored() {
    let mut buffer = MonoRingBuffer::new(10, 0.5).unwrap();
    buffer
        .append(&[1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0], 0.0)
        .unwrap();
    // Samples 2..7 are stored; the window of three ending before sample 6 is 4, 5, 6.
    assert_eq!(
        buffer.window_ending_at(6, 0.3).unwrap(),
        vec![4.0, 5.0, 6.0]
    );
    assert_eq!(buffer.window_ending_at(4, 0.5).unwrap(), vec![3.0, 4.0]);
    assert_eq!(buffer.window_ending_at(100, 0.2).unwrap(), vec![6.0, 7.0]);
    assert!(buffer.window_ending_at(2, 0.5).unwrap().is_empty());
}

#[test]
fn a_chunk_longer_than_the_capacity_keeps_its_tail() {
    let mut buffer = MonoRingBuffer::new(10, 0.3).unwrap();
    buffer.append(&[1.0, 2.0], 0.0).unwrap();
    buffer.append(&[3.0, 4.0, 5.0, 6.0], 0.2).unwrap();
    assert_eq!(buffer.latest_samples(3), vec![4.0, 5.0, 6.0]);
}

#[test]
fn timestamps_must_be_finite_and_monotonic() {
    let mut buffer = MonoRingBuffer::new(10, 0.5).unwrap();
    buffer.append(&[], 1.0).unwrap();
    assert!(buffer.append(&[1.0], 0.5).is_err());
    assert!(buffer.append(&[1.0], f64::NAN).is_err());
    assert!(buffer.append(&[f32::INFINITY], 2.0).is_err());
    assert!(MonoRingBuffer::new(0, 1.0).is_err());
    assert!(MonoRingBuffer::new(10, 0.0).is_err());
    // The sample count fits i64, but the corresponding f32 allocation cannot.
    assert!(MonoRingBuffer::new(1, (1_u64 << 61) as f64).is_err());
}

#[test]
fn an_unrepresentable_chunk_leaves_the_next_frame_unchanged() {
    let mut scheduler = FrameScheduler::new(1, 4.0).unwrap();
    assert!(scheduler.accept(u64::MAX, 3.0).is_err());
    assert!(scheduler.accept(1 << 62, 3.0).is_err());
    assert_eq!(
        scheduler.accept(1, 0.0).unwrap(),
        [FramePosition {
            packet_index: 0,
            sample_index: 0,
            timestamp_s: 0.0
        }]
    );
    assert!(scheduler.accept(u64::MAX, 3.0).is_err());
    assert_eq!(scheduler.samples_seen(), 1);
}

#[test]
fn the_last_partial_hop_needs_no_position_beyond_the_sample_clock() {
    let mut scheduler = FrameScheduler::new(1, (1_u64 << 62) as f64).unwrap();
    let frames = scheduler.accept(u64::MAX, 0.0).unwrap();
    assert_eq!(frames.len(), 4);
    assert_eq!(frames[3].sample_index, 3_u64 << 62);
    assert!(scheduler.accept(0, 0.0).unwrap().is_empty());
}

#[test]
fn the_scheduler_emits_one_position_per_hop_across_chunks() {
    // 1 kHz with a 4 ms hop: positions at samples 0, 4, 8; the second chunk starts at 5.
    let mut scheduler = FrameScheduler::new(1000, 0.004).unwrap();
    assert_eq!(scheduler.hop_samples(), 4);
    let first = scheduler.accept(5, 0.0).unwrap();
    let second = scheduler.accept(4, 0.005).unwrap();
    assert_eq!(
        [first, second].concat(),
        vec![
            FramePosition {
                packet_index: 0,
                sample_index: 0,
                timestamp_s: 0.0
            },
            FramePosition {
                packet_index: 1,
                sample_index: 4,
                timestamp_s: 0.004
            },
            FramePosition {
                packet_index: 2,
                sample_index: 8,
                timestamp_s: 0.008
            },
        ]
    );
    assert_eq!(scheduler.samples_seen(), 9);
    assert!(scheduler.accept(1, 0.001).is_err());
}

#[test]
fn durations_that_land_half_way_round_to_the_even_sample_count() {
    // 44,100 Hz * 0.025 s and 100 Hz * 0.025 s are 1102.5 and 2.5 in float64.
    let buffer = MonoRingBuffer::new(44_100, 0.025).unwrap();
    assert_eq!(buffer.capacity_samples(), 1102);
    let scheduler = FrameScheduler::new(100, 0.025).unwrap();
    assert_eq!(scheduler.hop_samples(), 2);
}
